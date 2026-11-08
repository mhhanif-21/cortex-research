"""Pengendali percakapan format dengan versi draft dan persetujuan eksplisit."""

from uuid import UUID, uuid4

from contracts.format_studio import DialogueDecision, FormatSpecification
from contracts.arxiv import parse_arxiv_reference
from compute_worker.service.gemini_stage_fallback import (
    GeminiProviderExhaustedError, GeminiProviderFatalError, GeminiProviderBudgetExceededError,
    GeminiCredentialError, GeminiApprovalError,
)
from . import prompts
from .pipeline import StudioPipeline
from .storage import content_hash
from .quality import QUALITY_CONTRACT_VERSION
from contracts.format_studio_identity import preview_hash


class StudioConversation:
    """Memisahkan keputusan model dari efek samping simpan dan generasi backend."""

    def __init__(self, store, sources, provider):
        """Mengikat komponen lokal tanpa menyentuh registry laporan produksi."""
        self.store = store
        self.sources = sources
        self.provider = provider
        self.pipeline = StudioPipeline(store, sources, provider)

    async def attach(self, owner, identifier, reference):
        """Menambah contoh unik sampai tiga tanpa menjalankan laporan biasa."""
        with self.store.exclusive(owner, identifier):
            room = self.store.load(owner, identifier)
            requested = parse_arxiv_reference(reference)
            for attached in room["examples"]:
                existing = parse_arxiv_reference(attached)
                if requested.identifier == existing.identifier:
                    if requested.revision and requested.revision != existing.revision:
                        raise ValueError("This paper is already attached with a different revision")
                    return room
            if len(room["examples"]) >= 3:
                raise ValueError("A Studio room accepts at most three example papers")
            source = await self.sources.attach(reference)
            if source["id"] not in room["examples"]:
                room["examples"].append(source["id"])
                room["summary"] = None
                room["state"] = "drafting"
                await self.store.checkpoint(room)
            return room

    async def chat(self, owner, identifier, text, request_id):
        """Memproses pesan satu kali dan menerapkan intent dalam konteks room lengkap."""
        UUID(request_id)
        with self.store.exclusive(owner, identifier):
            room = self.store.load(owner, identifier)
            if any(message.get("request_id") == request_id for message in room["messages"]):
                return room
            if room.get("pending_chat"):
                raise ValueError("Continue the pending message before sending another one")
            room["messages"].append({"role": "user", "text": text, "request_id": request_id})
            room["pending_chat"] = True
            await self.store.checkpoint(room)
            return await self._respond(room)

    async def _respond(self, room):
        """Membentuk spesifikasi dari percakapan nyata dan memisahkan coba dari publikasi."""
        start = len(self.provider.ledger)
        try:
            examples = []
            for identifier in room["examples"]:
                if hasattr(self.sources, "chat_summary"):
                    source = self.sources.load(identifier)
                    examples.append(self.sources.chat_summary(source))
                else:
                    examples.append({"id": identifier, "title": self.sources.load(identifier)["title"]})
            decision = await self.provider.invoke("studio_chat", prompts.CHAT, {
                "messages": [message for message in room["messages"] if not message.get("system_notice")][-14:],
                "conversation_summary": room.get("conversation_summary"),
                "current_specification": room["specification"],
                "state": room["state"], "final_summary": room["summary"],
                "previous_example_feedback": room.get("example_feedback", {}),
                "examples": examples,
            }, DialogueDecision, "format-studio-dialogue@1.0")
        except (GeminiProviderExhaustedError, GeminiProviderBudgetExceededError, GeminiProviderFatalError,
                GeminiCredentialError, GeminiApprovalError) as error:
            quota = "http_429" in {attempt.failure_kind for attempt in getattr(error, "attempts", ())}
            fatal = isinstance(error, (GeminiProviderFatalError, GeminiCredentialError, GeminiApprovalError))
            room["state"] = "failed_provider" if fatal else "paused_quota" if quota else "paused_provider"
            text = ("Layanan AI belum dapat digunakan. Konfigurasi layanan perlu diperiksa; pesan Anda tetap tersimpan."
                    if fatal else "Layanan AI sedang mencapai batas atau belum tersedia. Pesan Anda tersimpan dan dapat dilanjutkan nanti.")
            if isinstance(error, GeminiProviderBudgetExceededError):
                text = "Batas proses sesi ini tercapai. Pesan tersimpan; lanjutkan untuk meneruskan proses."
            notice = {"role": "assistant", "text": text, "system_notice": True, "status": room["state"]}
            if room["messages"][-1].get("system_notice"):
                room["messages"][-1] = notice
            else:
                room["messages"].append(notice)
            room.setdefault("chat_attempts", []).extend(self.provider.ledger[start:])
            await self.store.checkpoint(room)
            return room
        room.setdefault("chat_attempts", []).extend(self.provider.ledger[start:])
        if decision.updated_conversation_summary:
            room["conversation_summary"] = decision.updated_conversation_summary
        ignored_revision = decision.specification is not None and room["specification"] is not None and decision.intent != "revise"
        spec_changed = False
        if decision.specification is not None and not ignored_revision:
            updated = decision.specification.model_dump()
            if room.get("name"):
                updated["name"] = room["name"]
            if updated != room["specification"]:
                active = room["runs"].get(room["active_run"])
                if active and active["status"] in {"paused_quota", "paused_provider", "running"}:
                    active["status"] = "superseded"
                room["preview_queue"] = []
                room.update(specification=updated, spec_version=room["spec_version"] + 1, summary=None, state="drafting")
                spec_changed = True
        room["pending_chat"] = False
        reply = "Definisi format dipertahankan. Saya menerapkan masukan pada contoh yang diminta." if ignored_revision else decision.reply
        if decision.intent == "publish" and room.get("requires_explicit_publication"):
            reply = "Aturan akhir siap diperiksa. Konfirmasikan melalui Review and save format untuk menyimpan."
        message_data = {
            "role": "assistant", "text": reply,
            "intent": decision.intent, "spec_version": room["spec_version"],
        }
        if decision.intent == "revise" or spec_changed:
            message_data["artifact_type"] = "format_draft"
            message_data["specification_snapshot"] = room["specification"]
            message_data["updated_sections"] = decision.target_section_ids or []
        room["messages"].append(message_data)
        await self.store.checkpoint(room)
        if decision.clarification_required:
            room["state"] = "drafting"
        elif decision.intent == "preview" or (decision.intent == "revise" and decision.preview_requested):
            if not room.get("specification"):
                room["state"] = "drafting"
                room["messages"].append({"role": "assistant", "text": "Format draf belum ditentukan. Tentukan aturan format terlebih dahulu sebelum mencoba membuat contoh laporan."})
            elif not room.get("examples"):
                room["state"] = "drafting"
                room["messages"].append({"role": "assistant", "text": "Belum ada paper contoh yang dilampirkan. Silakan lampirkan contoh paper arXiv terlebih dahulu jika ingin membuat contoh laporan."})
            else:
                papers = decision.paper_ids or room["examples"][:1]
                if not set(papers).issubset(room["examples"]):
                    raise ValueError("Preview requested an unattached paper")
                if not {item.paper_id for item in decision.example_feedback}.issubset(room["examples"]):
                    raise ValueError("Feedback refers to an unattached paper")
                latest = next(message["text"] for message in reversed(room["messages"]) if message["role"] == "user")
                room["example_feedback"] = {item.paper_id: item.instructions for item in decision.example_feedback}
                for paper in papers:
                    room["example_feedback"].setdefault(paper, latest)
                previous = room["runs"].get(room.get("active_run"))
                if previous and previous["status"] in {"running", "paused_provider", "paused_quota"}:
                    previous["status"] = "superseded"
                room["preview_queue"] = list(papers)
                room["preview_run_ids"] = []
                room["previews_invalidated"] = False
                room["summary"] = None
                await self._previews(room)
        elif decision.intent in {"summarize", "publish"}:
            if decision.intent == "publish" and room["summary"] and not room.get("requires_explicit_publication"):
                self._publish(room)
            else:
                self._summarize(room)
        await self.store.checkpoint(room)
        return room

    async def _previews(self, room):
        """Mengolah contoh terpisah dan mempertahankan antrean Studio saat provider berhenti."""
        while room.get("preview_queue"):
            paper = room["preview_queue"][0]
            run = await self.pipeline.generate(room, paper)
            if run["status"] in {"paused_quota", "paused_provider"}:
                self._run_message(room, run)
                await self.store.checkpoint(room)
                return
            room["preview_queue"].pop(0)
            self._run_message(room, run)
            await self.store.checkpoint(room)
            if run["status"] == "needs_clarification":
                return
        if any(room["runs"][identifier]["status"] != "ready" for identifier in room.get("preview_run_ids", [])):
            room["state"] = "drafting"

    def _run_message(self, room, run):
        """Mencatat hasil nyata dan pertanyaan sumber sebagai pesan room yang dapat dibaca."""
        question = (run.get("plan") or {}).get("clarification_question")
        descriptions = {
            "ready": "Contoh laporan selesai dan siap dibaca.",
            "paused_quota": "Kuota AI sedang tidak tersedia. Kemajuan tersimpan; Anda dapat melanjutkan nanti.",
            "paused_provider": "Layanan AI sedang tidak tersedia. Kemajuan tersimpan; Anda dapat melanjutkan nanti.",
            "failed_quality": "Contoh belum memenuhi aturan format. Periksa temuan sebelum mencoba kembali.",
            "failed_provider": "Layanan AI tidak dapat menjalankan permintaan ini. Periksa konfigurasi layanan.",
            "failed_source": "Paper ini melampaui batas pemrosesan yang didukung. Pilih paper contoh lain agar isi sumber tidak terpotong.",
        }
        if run.get("failure") == "request_budget_exhausted":
            descriptions[run["status"]] = "Batas proses sesi ini tercapai. Kemajuan tersimpan; lanjutkan untuk meneruskan proses."
        room["messages"].append({
            "role": "assistant", "text": question or descriptions.get(run["status"], "Proses contoh belum selesai."),
            "run_id": run["id"], "status": run["status"], "spec_version": run["spec_version"],
            "artifact_type": "example_report" if run["status"] == "ready" else None,
        })

    async def continue_room(self, owner, identifier):
        """Melanjutkan pesan atau tahap Studio terjeda dengan identitas draft yang tetap."""
        with self.store.exclusive(owner, identifier):
            room = self.store.load(owner, identifier)
            if room.get("pending_chat"):
                return await self._respond(room)
            previous = room["runs"].get(room["active_run"])
            if not previous or previous["mode"] != "studio" or previous["status"] not in {"paused_quota", "paused_provider", "running"}:
                raise ValueError("There is no resumable Studio run")
            run = await self.pipeline.generate(room, previous["paper_id"], resume=True)
            if run["status"] not in {"paused_quota", "paused_provider"}:
                if room.get("preview_queue") and room["preview_queue"][0] == run["paper_id"]:
                    room["preview_queue"].pop(0)
                self._run_message(room, run)
                if run["status"] != "needs_clarification":
                    await self._previews(room)
            await self.store.checkpoint(room)
            return room

    def _summarize(self, room):
        """Membekukan ringkasan spesifikasi mutakhir sesudah ada contoh yang lulus."""
        ready = [run for run in room["runs"].values() if run["status"] == "ready" and run["spec_version"] == room["spec_version"]
                 and run.get("quality_contract_version") == QUALITY_CONTRACT_VERSION]
        batch = room.get("preview_run_ids", [])
        if room.get("previews_invalidated"):
            ready = []
        if batch and (room.get("preview_queue") or any(room["runs"][identifier]["status"] != "ready" for identifier in batch)):
            ready = []
        spec = FormatSpecification.model_validate(room["specification"])
        lines = [spec.name, spec.instructions]
        titles = {section.id: section.title for section in spec.sections}
        policies = {"auto": "dipilih bila membantu penjelasan", "never": "tidak disertakan",
                    "required": "wajib memakai aset sumber yang tersedia", "ask": "ditanyakan sebelum digunakan"}
        for section in spec.sections:
            description = [section.title, section.instructions, f"Panjang: {section.min_words}–{section.max_words} kata."]
            if section.required_topics:
                description.append("Pokok wajib: " + ", ".join(section.required_topics) + ".")
            if section.depends_on:
                description.append("Memakai konteks dari: " + ", ".join(titles[key] for key in section.depends_on) + ".")
            if section.coverage_from:
                description.append("Wajib menanggapi seluruh poin pada: " + ", ".join(titles[key] for key in section.coverage_from) + ".")
            description.extend(("Gambar: " + policies[section.figures] + ".", "Tabel: " + policies[section.tables] + "."))
            lines.append("\n".join(description))
        for relation in spec.length_rules:
            lines.append(f'Panjang {titles[relation.longer_section]} minimal {relation.minimum_ratio} kali panjang {titles[relation.shorter_section]}.')
        text = "\n\n".join(lines)
        if not ready:
            room["summary"] = None
            room["state"] = "drafting"
            room["messages"].append({
                "role": "assistant",
                "text": "Ini aturan draf format saat ini. Buka kartu Format untuk memeriksa setiap bagian, lalu coba contohnya sebelum menyimpan format.",
                "artifact_type": "format_draft",
                "specification_snapshot": room["specification"],
                "spec_version": room["spec_version"],
            })
            return
        room["summary"] = {"spec_hash": content_hash(room["specification"]), "text": text,
                           "summary_hash": content_hash({"text": text, "preview_hash": preview_hash(room)}),
                           "preview_hash": preview_hash(room), "spec_version": room["spec_version"]}
        room["state"] = "awaiting_confirmation"
        room["messages"].append({
            "role": "assistant",
            "text": "Aturan akhir format siap ditinjau pada kartu Format. Setuju untuk menyimpan format ini?",
            "artifact_type": "format_draft",
            "specification_snapshot": room["specification"],
            "spec_version": room["spec_version"],
        })

    def _publish(self, room):
        """Menyimpan format immutable hanya dari ringkasan yang masih sesuai draft."""
        summary = room["summary"]
        if summary["spec_hash"] != content_hash(room["specification"]) or summary["spec_version"] != room["spec_version"]:
            raise ValueError("The final summary is stale; confirm the updated rules first")
        if summary.get("preview_hash") != preview_hash(room):
            raise ValueError("Preview results changed; review the final summary again")
        room["published"] = {"format_id": room["id"], "revision": room["spec_version"],
                             "specification": room["specification"], "spec_hash": summary["spec_hash"],
                             "confirmation_id": str(uuid4())}
        room["state"] = "published"
        room["messages"].append({"role": "assistant", "text": "Format tersimpan dan siap digunakan."})
