"""Model domain arXiv terpadu, konstanta, dan adapter metadata Atom live."""

from __future__ import annotations

import asyncio
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime

_ID = re.compile(r"^(\d{4}\.\d{4,5})(?:v(\d+))?$")
_ID_EXTRACT = re.compile(r"(\d{4}\.\d{4,5})(?:v(\d+))?")
_URL = re.compile(r"^https://arxiv\.org/(?:abs|pdf)/(\d{4}\.\d{4,5})(?:v(\d+))?(?:\.pdf)?$")
_ATOM = "{http://www.w3.org/2005/Atom}"


class ManualArxivError(ValueError):
    """Base error for manual or on-demand arXiv operations."""


class ArxivNotFoundError(ManualArxivError):
    """Raised when the requested arXiv paper or revision cannot be found."""


class WithdrawnConfirmationRequired(ManualArxivError):
    """Raised when attempting to generate a report for a withdrawn paper without confirmation."""


@dataclass(frozen=True)
class ArxivReference:
    """Parsed arXiv identifier and optional revision."""
    identifier: str
    revision: str | None


@dataclass(frozen=True)
class ArxivMetadata:
    """Canonical metadata extracted from the official arXiv Atom feed."""
    identifier: str
    revision: str
    title: str
    abstract_en: str
    authors: list[str]
    published_at: datetime
    withdrawn: bool


@dataclass(frozen=True)
class ArxivSubcategory:
    """Satu subkategori sistem beserta kode arXiv dan kategori induknya."""

    key: str
    name: str
    arxiv_category: str
    parent: str


@dataclass(frozen=True)
class ArxivCategoryGroup:
    """Kategori induk dua tingkat beserta daftar subkategori sistem."""

    key: str
    name: str
    subcategories: tuple[ArxivSubcategory, ...]
_TAXONOMY_RAW = """
computer-science|Computer Science|cs.AI=Artificial Intelligence|cs.AR=Hardware Architecture|cs.CC=Computational Complexity|cs.CE=Computational Engineering, Finance, and Science|cs.CG=Computational Geometry|cs.CL=Natural Language Processing|cs.CR=Cryptography and Security|cs.CV=Computer Vision|cs.CY=Computers and Society|cs.DB=Databases|cs.DC=Distributed, Parallel, and Cluster Computing|cs.DL=Digital Libraries|cs.DM=Discrete Mathematics|cs.DS=Data Structures and Algorithms|cs.ET=Emerging Technologies|cs.FL=Formal Languages and Automata Theory|cs.GL=General Literature|cs.GR=Graphics|cs.GT=Computer Science and Game Theory|cs.HC=Human-Computer Interaction
computer-science|Computer Science|cs.IR=Information Retrieval|cs.IT=Information Theory|cs.LG=Machine Learning|cs.LO=Logic in Computer Science|cs.MA=Multiagent Systems|cs.MM=Multimedia|cs.MS=Mathematical Software|cs.NA=Numerical Analysis (CS)|cs.NE=Neural and Evolutionary Computing|cs.NI=Networking and Internet Architecture|cs.OH=Other Computer Science|cs.OS=Operating Systems|cs.PF=Performance|cs.PL=Programming Languages|cs.RO=Robotics|cs.SC=Symbolic Computation|cs.SD=Sound|cs.SE=Software Engineering|cs.SI=Social and Information Networks|cs.SY=Systems and Control (CS)
economics|Economics|econ.EM=Econometrics|econ.GN=General Economics|econ.TH=Theoretical Economics
electrical-engineering-and-systems-science|Electrical Engineering and Systems Science|eess.AS=Audio and Speech Processing|eess.IV=Image and Video Processing|eess.SP=Signal Processing|eess.SY=Systems and Control
mathematics|Mathematics|math.AC=Commutative Algebra|math.AG=Algebraic Geometry|math.AP=Analysis of PDEs|math.AT=Algebraic Topology|math.CA=Classical Analysis and ODEs|math.CO=Combinatorics|math.CT=Category Theory|math.CV=Complex Variables|math.DG=Differential Geometry|math.DS=Dynamical Systems|math.FA=Functional Analysis|math.GM=General Mathematics|math.GN=General Topology|math.GR=Group Theory|math.GT=Geometric Topology|math.HO=History and Overview
mathematics|Mathematics|math.IT=Information Theory (Math)|math.KT=K-Theory and Homology|math.LO=Logic|math.MG=Metric Geometry|math.MP=Mathematical Physics (Math)|math.NA=Numerical Analysis|math.NT=Number Theory|math.OA=Operator Algebras|math.OC=Optimization and Control|math.PR=Probability|math.QA=Quantum Algebra|math.RA=Rings and Algebras|math.RT=Representation Theory|math.SG=Symplectic Geometry|math.SP=Spectral Theory|math.ST=Statistics Theory (Math)
physics|Physics|astro-ph.CO=Cosmology and Nongalactic Astrophysics|astro-ph.EP=Earth and Planetary Astrophysics|astro-ph.GA=Astrophysics of Galaxies|astro-ph.HE=High Energy Astrophysical Phenomena|astro-ph.IM=Instrumentation and Methods for Astrophysics|astro-ph.SR=Solar and Stellar Astrophysics|cond-mat.dis-nn=Disordered Systems and Neural Networks|cond-mat.mes-hall=Mesoscale and Nanoscale Physics|cond-mat.mtrl-sci=Materials Science|cond-mat.other=Other Condensed Matter|cond-mat.quant-gas=Quantum Gases|cond-mat.soft=Soft Condensed Matter|cond-mat.stat-mech=Statistical Mechanics|cond-mat.str-el=Strongly Correlated Electrons|cond-mat.supr-con=Superconductivity
physics|Physics|gr-qc=General Relativity and Quantum Cosmology|hep-ex=High Energy Physics - Experiment|hep-lat=High Energy Physics - Lattice|hep-ph=High Energy Physics - Phenomenology|hep-th=High Energy Physics - Theory|math-ph=Mathematical Physics|nlin.AO=Adaptation and Self-Organizing Systems|nlin.CD=Chaotic Dynamics|nlin.CG=Cellular Automata and Lattice Gases|nlin.PS=Pattern Formation and Solitons|nlin.SI=Exactly Solvable and Integrable Systems|nucl-ex=Nuclear Experiment|nucl-th=Nuclear Theory
physics|Physics|physics.acc-ph=Accelerator Physics|physics.ao-ph=Atmospheric and Oceanic Physics|physics.app-ph=Applied Physics|physics.atm-clus=Atomic and Molecular Clusters|physics.atom-ph=Atomic Physics|physics.bio-ph=Biological Physics|physics.chem-ph=Chemical Physics|physics.class-ph=Classical Physics|physics.comp-ph=Computational Physics|physics.data-an=Data Analysis, Statistics and Probability|physics.ed-ph=Physics Education|physics.flu-dyn=Fluid Dynamics|physics.gen-ph=General Physics|physics.geo-ph=Geophysics|physics.hist-ph=History and Philosophy of Physics|physics.ins-det=Instrumentation and Detectors|physics.med-ph=Medical Physics|physics.optics=Optics|physics.plasm-ph=Plasma Physics|physics.pop-ph=Popular Physics|physics.soc-ph=Physics and Society|physics.space-ph=Space Physics|quant-ph=Quantum Physics
quantitative-biology|Quantitative Biology|q-bio.BM=Biomolecules|q-bio.CB=Cell Behavior|q-bio.GN=Genomics|q-bio.MN=Molecular Networks|q-bio.NC=Neurons and Cognition|q-bio.OT=Other Quantitative Biology|q-bio.PE=Populations and Evolution|q-bio.QM=Quantitative Methods|q-bio.SC=Subcellular Processes|q-bio.TO=Tissues and Organs
quantitative-finance|Quantitative Finance|q-fin.CP=Computational Finance|q-fin.EC=Economics|q-fin.GN=General Finance|q-fin.MF=Mathematical Finance|q-fin.PM=Portfolio Management|q-fin.PR=Pricing of Securities|q-fin.RM=Risk Management|q-fin.ST=Statistical Finance|q-fin.TR=Trading and Market Microstructure
statistics|Statistics|stat.AP=Applications|stat.CO=Computation|stat.ME=Methodology|stat.ML=Statistical Machine Learning|stat.OT=Other Statistics|stat.TH=Statistics Theory
"""
_LEGACY_KEYS = {
    "cs.AI": "ai", "cs.LG": "machine-learning", "cs.CL": "nlp",
    "cs.CV": "computer-vision", "cs.IR": "information-retrieval", "stat.ML": "statistical-ml",
}

CATEGORY_ALIASES: dict[str, str] = {
    "rag": "information-retrieval", "graph-rag": "information-retrieval",
    "agentic ai": "ai", "knowledge graphs": "ai", "explainable ai": "ai",
    "federated learning": "machine-learning", "transfer learning": "machine-learning",
    "fine-tuning": "machine-learning", "system design": "ai", "ai safety": "ai",
    "ai evaluation": "ai", "llm": "nlp", "large language models": "nlp",
    "computation and language": "nlp",
    "computer vision and pattern recognition": "computer-vision",
}


def _build_taxonomy() -> tuple[ArxivCategoryGroup, ...]:
    """Membangun taksonomi kurasi dua tingkat dari tabel teks ringkas."""

    groups: list[ArxivCategoryGroup] = []
    for line in _TAXONOMY_RAW.strip().splitlines():
        group_key, group_name, *items = [part.strip() for part in line.split("|") if part.strip()]
        subcategories = tuple(
            ArxivSubcategory(_LEGACY_KEYS.get(code, code.casefold().replace(".", "-")), name, code, group_key)
            for code, name in (item.split("=", 1) for item in items)
        )
        if groups and groups[-1].key == group_key:
            groups[-1] = ArxivCategoryGroup(group_key, group_name, groups[-1].subcategories + subcategories)
        else:
            groups.append(ArxivCategoryGroup(group_key, group_name, subcategories))
    return tuple(groups)


ARXIV_TAXONOMY = _build_taxonomy()
SYSTEM_CATEGORIES: dict[str, tuple[str, str]] = {
    sub.key: (sub.name, sub.arxiv_category) for group in ARXIV_TAXONOMY for sub in group.subcategories
}
ALLOWED_CATEGORIES: dict[str, tuple[str, str]] = {key: SYSTEM_CATEGORIES[key] for key in _LEGACY_KEYS.values()}
_CATALOG_INDEX: dict[str, str] = dict(CATEGORY_ALIASES)
for _key, (_name, _code) in SYSTEM_CATEGORIES.items():
    _CATALOG_INDEX.update({_key: _key, _name.casefold(): _key, _code.casefold(): _key})
del _key, _name, _code


def resolve_catalog_key(value: str) -> str | None:
    """Memetakan nama, kode arXiv, alias, atau key menjadi key sistem kanonik."""

    if not isinstance(value, str):
        return None
    return _CATALOG_INDEX.get(value.strip().casefold())


def resolve_catalog_entry(value: str) -> tuple[str, str, str] | None:
    """Mengembalikan key, nama tampilan, dan kode arXiv untuk satu nilai katalog."""

    key = resolve_catalog_key(value)
    if key is None:
        return None
    name, code = SYSTEM_CATEGORIES[key]
    return key, name, code


def parse_arxiv_reference(value: str) -> ArxivReference:
    """Parse a raw user input (arXiv ID, URL, or abs/pdf link) into a canonical ArxivReference."""
    normalized = value.strip()
    if "?" in normalized:
        normalized = normalized.split("?", 1)[0]
    if "#" in normalized:
        normalized = normalized.split("#", 1)[0]
    normalized = normalized.rstrip("/")
    match = _ID_EXTRACT.search(normalized)
    if not match:
        raise ManualArxivError("arxiv_input must be an Arxiv ID or https://arxiv.org URL")
    return ArxivReference(match.group(1), f"v{match.group(2)}" if match.group(2) else None)


class ArxivLiveMetadataAdapter:
    """Official HTTPS Atom lookup; no synthetic metadata is available at runtime."""

    async def resolve(self, reference: ArxivReference) -> ArxivMetadata:
        """Meresolusi referensi arxiv menjadi metadata live dari arxiv API."""
        query = urllib.parse.urlencode({"id_list": reference.identifier + (reference.revision or "")})
        url = f"https://export.arxiv.org/api/query?{query}"
        try:
            payload = await asyncio.to_thread(self._fetch, url)
        except (OSError, TimeoutError) as exc:
            raise ManualArxivError("Arxiv metadata is temporarily unavailable") from exc
        try:
            root = ET.fromstring(payload)
        except ET.ParseError as exc:
            raise ManualArxivError("Arxiv returned invalid metadata") from exc
        entry = root.find(f"{_ATOM}entry")
        if entry is None:
            raise ArxivNotFoundError("Arxiv paper not found")
        identifier = (entry.findtext(f"{_ATOM}id") or "").rstrip("/").rsplit("/", 1)[-1]
        parsed = _ID.fullmatch(identifier)
        if parsed is None:
            raise ManualArxivError("Arxiv returned an invalid identifier")
        revision = f"v{parsed.group(2) or '1'}"
        if reference.revision and revision != reference.revision:
            raise ArxivNotFoundError("requested Arxiv revision was not found")
        title = " ".join((entry.findtext(f"{_ATOM}title") or "").split())
        abstract = " ".join((entry.findtext(f"{_ATOM}summary") or "").split())
        try:
            published = datetime.fromisoformat(
                (entry.findtext(f"{_ATOM}published") or "").replace("Z", "+00:00")
            )
        except ValueError as exc:
            raise ManualArxivError("Arxiv metadata has an invalid publication time") from exc
        if not title or not abstract:
            raise ManualArxivError("Arxiv metadata is incomplete")
        authors = [" ".join((a.findtext(f"{_ATOM}name") or "").split()) for a in entry.findall(f"{_ATOM}author")]
        withdrawn = "withdrawn" in abstract.casefold() or "withdrawn" in title.casefold()
        return ArxivMetadata(parsed.group(1), revision, title, abstract, [a for a in authors if a], published, withdrawn)

    @staticmethod
    def _fetch(url: str) -> bytes:
        for attempt in range(2):
            try:
                try:
                    import httpx
                    resp = httpx.get(
                        url,
                        headers={"User-Agent": "cortex-research/2.0", "Accept": "*/*"},
                        timeout=30.0,
                        follow_redirects=True,
                    )
                    resp.raise_for_status()
                    return resp.content
                except ImportError:
                    pass
                req = urllib.request.Request(
                    url,
                    headers={
                        "User-Agent": "cortex-research/2.0",
                        "Accept": "*/*",
                        "Accept-Encoding": "gzip, deflate",
                    },
                )
                with urllib.request.urlopen(req, timeout=30) as response:
                    payload = response.read(1_000_000)
                    if hasattr(response, "headers") and response.headers.get("Content-Encoding") in ("gzip", "deflate"):
                        import gzip
                        try:
                            payload = gzip.decompress(payload)
                        except Exception:
                            pass
                    return payload
            except (OSError, TimeoutError, Exception):
                if attempt == 0:
                    time.sleep(2)
                    continue
                raise

    async def search_by_category(self, category: str, max_results: int = 30) -> list[ArxivMetadata]:
        """Mencari metadata arxiv terbaru berdasarkan kategori tertentu."""
        query = urllib.parse.urlencode({
            "search_query": f"cat:{category}",
            "sortBy": "submittedDate",
            "sortOrder": "descending",
            "max_results": max_results,
        })
        url = f"https://export.arxiv.org/api/query?{query}"
        try:
            payload = await asyncio.to_thread(self._fetch, url)
        except (OSError, TimeoutError) as exc:
            raise ManualArxivError("Arxiv metadata is temporarily unavailable") from exc
        try:
            root = ET.fromstring(payload)
        except ET.ParseError as exc:
            raise ManualArxivError("Arxiv returned invalid metadata") from exc

        results = []
        for entry in root.findall(f"{_ATOM}entry"):
            identifier = (entry.findtext(f"{_ATOM}id") or "").rstrip("/").rsplit("/", 1)[-1]
            parsed = _ID.fullmatch(identifier)
            if parsed is None:
                continue
            revision = f"v{parsed.group(2) or '1'}"
            title = " ".join((entry.findtext(f"{_ATOM}title") or "").split())
            abstract = " ".join((entry.findtext(f"{_ATOM}summary") or "").split())
            try:
                published = datetime.fromisoformat(
                    (entry.findtext(f"{_ATOM}published") or "").replace("Z", "+00:00")
                )
            except ValueError:
                continue
            if not title or not abstract:
                continue
            authors = [" ".join((a.findtext(f"{_ATOM}name") or "").split()) for a in entry.findall(f"{_ATOM}author")]
            withdrawn = "withdrawn" in abstract.casefold() or "withdrawn" in title.casefold()
            results.append(ArxivMetadata(parsed.group(1), revision, title, abstract, [a for a in authors if a], published, withdrawn))
        return results

    async def check_html_availability(self, identifier: str, revision: str | None = None) -> tuple[bool, str | None]:
        """Pre-check whether full-text HTML is available on native arXiv or ar5iv."""
        headers = {"User-Agent": "cortex-research/2.0 (+source-precheck)"}
        rev_suffix = revision if revision else ""
        for mode, host in [("native_arxiv_html", "arxiv.org"), ("ar5iv_html", "ar5iv.labs.arxiv.org")]:
            urls = [f"https://{host}/html/{identifier}{rev_suffix}"]
            if rev_suffix:
                urls.append(f"https://{host}/html/{identifier}")
            for url in urls:
                try:
                    sample = await asyncio.to_thread(self._fetch_sample, url, headers)
                    if sample:
                        lower = sample.lower()
                        if "<html" in lower and (
                            "ltx_document" in lower
                            or "<article" in lower
                            or "ltx_page_main" in lower
                        ):
                            return True, mode
                except Exception:
                    continue
        return False, None

    @staticmethod
    def _fetch_sample(url: str, headers: dict[str, str]) -> str | None:
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=10) as resp:
                if resp.status == 200:
                    chunks = []
                    total = 0
                    max_sample = 131072  # Read up to 128 KB
                    while total < max_sample:
                        chunk = resp.read(min(32768, max_sample - total))
                        if not chunk:
                            break
                        chunks.append(chunk)
                        total += len(chunk)
                        decoded = b"".join(chunks).decode("utf-8", errors="ignore")
                        lower = decoded.lower()
                        if "<html" in lower and (
                            "ltx_document" in lower
                            or "<article" in lower
                            or "ltx_page_main" in lower
                        ):
                            return decoded
                    return b"".join(chunks).decode("utf-8", errors="ignore")
        except Exception:
            return None
        return None


__all__ = [
    "ALLOWED_CATEGORIES",
    "ARXIV_TAXONOMY",
    "CATEGORY_ALIASES",
    "SYSTEM_CATEGORIES",
    "ArxivCategoryGroup",
    "ArxivLiveMetadataAdapter",
    "ArxivMetadata",
    "ArxivNotFoundError",
    "ArxivReference",
    "ArxivSubcategory",
    "ManualArxivError",
    "WithdrawnConfirmationRequired",
    "parse_arxiv_reference",
    "resolve_catalog_entry",
    "resolve_catalog_key",
]
