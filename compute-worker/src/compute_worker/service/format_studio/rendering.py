"""Materialisasi hasil percobaan sebagai HTML aman dengan aset dan tabel sumber nyata."""

from html import escape
import re


def render_report(specification, source: dict, outputs: list[dict], review: dict) -> str:
    """Merender teks ter-escape dan visual manifest tanpa HTML atau URL dari model."""
    visuals = {item["id"]: item for item in source["visuals"]}
    blocks = [f'<h1>{escape(specification.name)}</h1>', f'<p>{escape(source["title"])}</p>',
              f'<p><a href="{escape(source["source_url"], quote=True)}">arXiv {escape(source["id"])}</a></p>']
    for rule, output in zip(specification.sections, outputs, strict=True):
        blocks.append(f'<section><h2>{escape(rule.title)}</h2>')
        for point in output["points"]:
            blocks.append(f'<p data-point-id="{escape(point["id"], quote=True)}">{escape(point["text"])}</p>')
        for identifier in output["visual_ids"]:
            visual = visuals[identifier]
            blocks.append('<figure>')
            if visual["kind"] == "figure":
                path = visual["asset_path"]
                local_asset = path and re.fullmatch(r"/assets/[0-9a-f]{64}/[0-9a-f]{64}", path)
                durable_asset = path and re.fullmatch(r"/v1/format-studio/rooms/[0-9a-f-]{36}/assets/[0-9a-f-]{36}", path)
                if not local_asset and not durable_asset:
                    raise ValueError("Visual asset path is not a materialized source image")
                image_path = ".." + path if local_asset else path
                blocks.append(f'<img src="{image_path}" alt="{escape(visual["caption"], quote=True)}">')
            else:
                blocks.append('<table>')
                for row in visual["table_rows"]:
                    blocks.append('<tr>' + ''.join(f'<td>{escape(cell)}</td>' for cell in row) + '</tr>')
                blocks.append('</table>')
            blocks.append(f'<figcaption>{escape(visual["caption"])}</figcaption></figure>')
        if output["visual_explanation"]:
            blocks.append(f'<p>{escape(output["visual_explanation"])}</p>')
        blocks.append('</section>')
    style = 'body{max-width:850px;margin:40px auto;padding:24px;font:16px/1.7 system-ui;color:#242424}img{max-width:100%;height:auto}table{border-collapse:collapse;font-size:13px}td{border:1px solid #aaa;padding:6px}figure{margin:24px 0;overflow:auto}figcaption{font-size:13px;color:#555}'
    return '<!doctype html><html lang="id"><meta charset="utf-8"><title>Studio preview</title><style>' + style + '</style><body>' + ''.join(blocks) + '</body></html>'
