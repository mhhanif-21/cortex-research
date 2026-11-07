"""Mengadaptasi hasil custom ke transaksi publikasi dan lifecycle aset laporan existing."""

from uuid import UUID
from contracts.report_document import ReportDocument
from contracts.report_document_html import document_html
from contracts.report_document_markdown import document_markdown
from compute_worker.domain.report_asset_identity import report_id_for_job, asset_id_for_visual, core_asset_path
from compute_worker.service.report_formats.artifacts import FormatArtifacts
from compute_worker.service.report_formats.persistence import FormatPublication
from compute_worker.service.v2_report_models import PrivateReportAsset


def prepare_publication(job, payload: dict, run: dict, source: dict, local_store) -> FormatPublication:
    """Mengikat revisi dan gambar terpilih ke identitas laporan yang stabil per job."""
    document = ReportDocument.model_validate(run["document"])
    document.format_key = payload["format_id"]
    document.format_revision = payload["revision"]
    report_id = report_id_for_job(job.id)
    visuals = {visual["id"]: visual for visual in source["visuals"]}
    assets = {}
    for section in document.sections:
        for block in section.blocks:
            if block.type != "figure":
                continue
            visual = visuals[block.source_visual_id]
            path = visual["asset_path"]
            content_hash = "sha256:" + path.rsplit("/", 1)[-1]
            asset_id = asset_id_for_visual(report_id, visual["id"], content_hash, attempt_number=job.attempt_count)
            asset = PrivateReportAsset(asset_id=asset_id, report_id=report_id, tenant_id=job.tenant_id,
                user_id=job.user_id, visual_id=visual["id"], source_hash=source["source_hash"],
                content_hash=content_hash, content_type="image/jpeg",
                payload=local_store.artifacts.read("private://" + path.lstrip("/")))
            asset.validate()
            assets[visual["id"]] = asset
            block.asset_path = core_asset_path(report_id, asset_id)
    ledger = run["provider_attempts"]
    artifacts = FormatArtifacts(pipeline_version="custom_format_v1", graph_version="custom-format-graph-v1",
        final_markdown=document_markdown(document), gate={"passed": True, "quality_contract_version": run["quality_contract_version"]},
        stage_payloads={"plan": run["plan"], "outputs": run["outputs"], "review": run["review"], "provider_attempts": ledger},
        models={item["stage"]: item["model"] for item in ledger if item["status"] == "succeeded"}, logical_calls=len(ledger))
    return FormatPublication(tenant_id=job.tenant_id, user_id=job.user_id, paper_id=UUID(payload["paper_id"]),
        pipeline_version="custom_format_v1", graph_version=artifacts.graph_version, source_hash=source["source_hash"],
        artifacts=artifacts, format_id=UUID(payload["format_id"]), format_revision=payload["revision"],
        document=document, report_id=report_id, job_id=job.id, asset_records=tuple(assets.values()), html_content=document_html(document))
