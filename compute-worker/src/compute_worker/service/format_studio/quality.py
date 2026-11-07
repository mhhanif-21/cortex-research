"""Pemeriksaan deterministik bukti, ukuran, dependensi dan visual laporan custom."""

import re

from contracts.format_studio import FormatSpecification, StudioPlan, SectionOutput
from compute_worker.service.report_formats.language import is_indonesian_text

QUALITY_CONTRACT_VERSION = "format-studio-quality@5"
NUMERIC_PATTERN = re.compile(r"(?<![A-Za-z0-9.,])\d+(?:[.,]\d+)*(?!\d|[.,]\d)")


def numeric_tokens(text: str) -> set[str]:
    """Mengambil angka utuh termasuk desimal yang menempel pada unit tanpa mencocokkan substring."""
    return {match.group(0) for match in NUMERIC_PATTERN.finditer(text)}


def canonicalize_numeric_prose(text: str, allowed_tokens) -> str:
    """Menyalin format sumber untuk alias koma desimal pendek; pemisah ribuan ambigu tetap ditolak."""
    allowed = set(allowed_tokens)
    aliases = {token.replace(".", ","): token for token in allowed if re.fullmatch(r"\d+\.\d{1,2}", token)}
    return NUMERIC_PATTERN.sub(lambda match: match.group(0) if match.group(0) in allowed
                              else aliases.get(match.group(0), match.group(0)), text)


def source_number_tokens(source: dict) -> set[str]:
    """Mengambil token numerik utuh agar nilai tidak lolos sebagai substring angka lain."""
    text = "\n".join(section["heading"] + " " + section["text"] for section in source["sections"])
    text += "\n" + "\n".join(visual["caption"] + " " + " ".join(
        cell for row in visual["table_rows"] for cell in row) for visual in source["visuals"])
    return numeric_tokens(text)


def evidence_catalog(source: dict) -> dict[str, dict]:
    """Membuat potongan teks deterministik agar model cukup memilih identitas bukti."""
    catalog = {}
    for section in source["sections"]:
        words = section["text"].split()
        for index, start in enumerate(range(0, len(words), 65)):
            identifier = f'{section["id"]}:e{index}'
            catalog[identifier] = {"evidence_id": identifier, "source_section_id": section["id"],
                                   "quote": " ".join(words[start:start + 85])}
    for visual in source["visuals"]:
        identifier = "visual:" + visual["id"]
        catalog[identifier] = {"evidence_id": identifier, "source_section_id": visual.get("source_section_id", "visual"),
                               "quote": visual["caption"]}
    return catalog


def bind_evidence(evidence, source: dict) -> None:
    """Mengisi bukti hanya dari teks sumber asli yang ditunjuk ID tervalidasi."""
    catalog = evidence_catalog(source)
    for item in evidence:
        selected = catalog.get(item.evidence_id)
        if selected is not None:
            item.source_section_id = selected["source_section_id"]
            item.quote = selected["quote"]


def word_count(section: dict) -> int:
    """Menghitung kata isi tanpa caption, judul, kutipan bukti atau tabel sumber."""
    prose = " ".join(point["text"] for point in section["points"])
    return len(re.findall(r"\S+", prose + " " + section.get("visual_explanation", "")))


def evidence_findings(evidence, source: dict) -> list[str]:
    """Menolak kutipan yang tidak ada pada bagian sumber yang diklaim."""
    catalog = evidence_catalog(source)
    return [f"Evidence reference {item.evidence_id} is not bound to the source catalog"
            for item in evidence if item.evidence_id not in catalog
            or item.source_section_id != catalog[item.evidence_id]["source_section_id"]
            or item.quote != catalog[item.evidence_id]["quote"]]


def validate_plan(plan: StudioPlan, specification: FormatSpecification, source: dict) -> StudioPlan:
    """Menolak rencana yang memalsukan bukti atau menyimpang dari struktur format."""
    if [section.section_id for section in plan.sections] != [section.id for section in specification.sections]:
        raise ValueError("Plan section identities/order do not match specification")
    visuals = {visual["id"] for visual in source["visuals"] if visual["available"]}
    catalog = {visual["id"]: visual for visual in source["visuals"]}
    for rule, section in zip(specification.sections, plan.sections, strict=True):
        bind_evidence(section.evidence, source)
        if evidence_findings(section.evidence, source):
            raise ValueError("Plan quotes are not grounded in their source sections")
        # ID bukti caption merupakan alias aset yang sama, bukan izin memilih visual baru.
        section.visual_ids = [identifier.removeprefix("visual:")
                              if identifier.startswith("visual:") and identifier.removeprefix("visual:") in catalog
                              else identifier for identifier in section.visual_ids]
        missing = set(section.visual_ids) - visuals
        if missing - catalog.keys():
            raise ValueError("Plan invents visual IDs outside the source manifest")
        if missing:
            caption = "; ".join(catalog[identifier]["caption"] for identifier in sorted(missing))
            plan.clarification_question = f"Visual yang paling relevan tidak dapat diambil: {caption}. Bolehkah memakai visual lain yang tersedia atau melanjutkan tanpa visual tersebut?"
            section.visual_ids = [identifier for identifier in section.visual_ids if identifier in visuals]
        selected = [visual for visual in source["visuals"] if visual["id"] in section.visual_ids]
        if selected and not section.visual_reason.strip():
            raise ValueError("Selected visuals require a substantive planning reason")
        for kind, policy in (("figure", rule.figures), ("table", rule.tables)):
            available = any(visual["kind"] == kind and visual["available"] for visual in source["visuals"])
            included = any(visual["kind"] == kind for visual in selected)
            if policy == "never" and included:
                raise ValueError(f"Plan selected a prohibited {kind} in {rule.id}")
            if policy == "ask" or (policy == "required" and not available):
                plan.clarification_question = plan.clarification_question or f"Bagaimana penggunaan {kind} pada bagian {rule.title}? Sumber mungkin tidak menyediakan aset yang sesuai."
            elif policy == "required" and not included and not plan.clarification_question:
                raise ValueError(f"Plan must select an available {kind} for {rule.id}")
    return plan


def section_findings(rule, output: SectionOutput, source: dict, previous: list[dict]) -> list[str]:
    """Memeriksa batas isi dan hubungan bagian tanpa menganggap ID cukup membuktikan makna."""
    issues = []
    if output.section_id != rule.id:
        issues.append("Section ID differs from its rule")
    count = word_count(output.model_dump())
    if count < rule.min_words or count > rule.max_words:
        issues.append(f"Word count {count} must be between {rule.min_words} and {rule.max_words}")
    identifiers = [point.id for point in output.points]
    earlier = {point["id"] for section in previous for point in section["points"]}
    if len(set(identifiers)) != len(identifiers) or set(identifiers) & earlier:
        issues.append("Point IDs must be unique across the report")
    needed = {point["id"] for section in previous if section["section_id"] in rule.coverage_from
              for point in section["points"]}
    addressed = {identifier for point in output.points for identifier in point.addresses}
    if needed - addressed:
        issues.append("Respond substantively to these missing dependency points: " + ", ".join(sorted(needed - addressed)))
    if addressed - earlier:
        issues.append("Addresses refers to unknown point IDs")
    for point in output.points:
        issues.extend(evidence_findings(point.evidence, source))
        if any(identifier in point.text for identifier in earlier | set(identifiers)):
            issues.append("Replace internal point IDs in prose with natural language descriptions")
    shingles = []
    for point in output.points:
        words = re.findall(r"\w+", point.text.casefold())
        tokens = {tuple(words[index:index + 5]) for index in range(max(0, len(words) - 4))}
        if len(words) >= 12 and any(len(tokens & earlier_tokens) / max(1, len(tokens | earlier_tokens)) > 0.72 for earlier_tokens in shingles):
            issues.append("Remove repeated or near-duplicate paragraphs; add distinct grounded detail instead")
        shingles.append(tokens)
    prose = " ".join(point.text for point in output.points) + " " + output.visual_explanation
    numbers = sorted(numeric_tokens(prose) - source_number_tokens(source))
    if numbers:
        issues.append("Copy numeric values and separators exactly from source; unsupported tokens: " + ", ".join(numbers))
    visuals = {visual["id"]: visual for visual in source["visuals"] if visual["available"]}
    if len(set(output.visual_ids)) != len(output.visual_ids):
        issues.append("Visual IDs must be unique within a section")
    for identifier in output.visual_ids:
        visual = visuals.get(identifier)
        if visual is None:
            issues.append("Visual is not available in source")
        elif (rule.figures if visual["kind"] == "figure" else rule.tables) == "never":
            issues.append("Selected visual violates user exclusion")
    for kind, policy in (("figure", rule.figures), ("table", rule.tables)):
        available = {identifier for identifier, visual in visuals.items() if visual["kind"] == kind}
        if policy == "required" and not available.intersection(output.visual_ids):
            issues.append(f"A source {kind} is required, or user clarification is needed")
    if output.visual_ids and not output.visual_explanation.strip():
        issues.append("Selected visuals need an explanation")
    return issues


def report_findings(specification: FormatSpecification, outputs: list[dict], source: dict) -> list[dict]:
    """Memeriksa setiap bagian dan rasio panjang pada laporan materialisasi mutakhir."""
    issues = []
    previous = []
    for rule, body in zip(specification.sections, outputs, strict=True):
        for issue in section_findings(rule, SectionOutput.model_validate(body), source, previous):
            issues.append({"section_id": rule.id, "issue": issue})
        if specification.language.casefold() in {"indonesian", "bahasa indonesia", "id"}:
            texts = [point["text"] for point in body["points"]] + [body.get("visual_explanation", "")]
            if any(not is_indonesian_text(text) for text in texts if text):
                issues.append({"section_id": rule.id, "issue": "Write every sentence in Indonesian; preserve technical names only"})
        previous.append(body)
    lengths = {body["section_id"]: word_count(body) for body in outputs}
    for rule in specification.length_rules:
        if lengths[rule.longer_section] < lengths[rule.shorter_section] * rule.minimum_ratio:
            issues.append({"section_id": rule.longer_section,
                           "issue": f"Must be at least {rule.minimum_ratio} times the word count of {rule.shorter_section}"})
    return issues
