"""Taksonomi dan resolver kategori arXiv kanonik untuk Core dan worker."""

from dataclasses import dataclass
from functools import lru_cache
import re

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
# Nama kompatibilitas lama menunjuk katalog lengkap, bukan allowlist terpisah.
ALLOWED_CATEGORIES = SYSTEM_CATEGORIES
_CATALOG_INDEX: dict[str, str] = dict(CATEGORY_ALIASES)
for _key, (_name, _code) in SYSTEM_CATEGORIES.items():
    _CATALOG_INDEX.update({_key: _key, _name.casefold(): _key, _code.casefold(): _key})
del _key, _name, _code


def resolve_catalog_key(value: str, groups: tuple[ArxivCategoryGroup, ...] | None = None) -> str | None:
    """Memetakan nama, kode arXiv, alias, atau key menjadi key sistem kanonik."""

    if not isinstance(value, str):
        return None
    return _catalog_index(groups).get(value.strip().casefold())


def resolve_catalog_entry(
    value: str, groups: tuple[ArxivCategoryGroup, ...] | None = None,
) -> tuple[str, str, str] | None:
    """Mengembalikan key, nama tampilan, dan kode arXiv untuk satu nilai katalog."""

    key = resolve_catalog_key(value, groups)
    if key is None:
        return None
    entries = SYSTEM_CATEGORIES if groups is None else _catalog_entries(groups)
    name, code = entries[key]
    return key, name, code


@lru_cache(maxsize=8)
def _catalog_entries(groups: tuple[ArxivCategoryGroup, ...]) -> dict[str, tuple[str, str]]:
    """Membentuk indeks snapshot katalog dinamis tanpa mengubah data katalog kurasi."""
    return {sub.key: (sub.name, sub.arxiv_category) for group in groups for sub in group.subcategories}


@lru_cache(maxsize=8)
def _catalog_index(groups: tuple[ArxivCategoryGroup, ...] | None) -> dict[str, str]:
    """Memakai indeks snapshot yang sama untuk nama, kode, key, dan alias lama."""
    if groups is None:
        return _CATALOG_INDEX
    index = {alias: key for alias, key in CATEGORY_ALIASES.items() if key in _catalog_entries(groups)}
    for key, (name, code) in _catalog_entries(groups).items():
        index.update({key.casefold(): key, name.casefold(): key, code.casefold(): key})
    return index


def resolve_category_metadata(name: str, description: str | None) -> tuple[str, str, str] | None:
    """Membaca identitas katalog yang dipersist agar kategori live dapat dipakai worker."""
    parts = (description or "").split(":")
    if len(parts) == 3 and parts[0] == "system":
        key, code = parts[1:]
        if re.fullmatch(r"[A-Za-z][A-Za-z0-9-]*(?:\.[A-Za-z][A-Za-z0-9-]*)?", code):
            # Metadata lama dapat memakai key internal berbeda; kode tetap dibatasi sintaks kategori.
            if re.fullmatch(r"[a-z][a-z0-9-]{0,127}", key):
                return key, name, code
    return resolve_catalog_entry(name)
