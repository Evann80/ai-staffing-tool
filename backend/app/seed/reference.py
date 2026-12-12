"""Static reference data for the generator. Everything here is fictional or generic."""

from dataclasses import dataclass
from decimal import Decimal

# Effort is a fraction of a full-time person.
FULL_TIME = Decimal("1")
FOUR_DAYS = Decimal("0.8")  # four days a week
HALF_TIME = Decimal("0.5")
ONE_HOUR = Decimal("0.125")  # one hour of an eight-hour day
EFFORT_LABELS = {
    FULL_TIME: "full time",
    FOUR_DAYS: "four days a week",
    HALF_TIME: "half time",
    ONE_HOUR: "one hour",
}

REGIONS = {
    "FR": "France",
    "UKI": "UK & Ireland",
    "DACH": "DACH",
    "NA": "North America",
    "APAC": "APAC",
}


@dataclass(frozen=True)
class CountryRef:
    """A country where people and customers are based, and what is drawn for it."""

    code: str
    name: str
    region: str
    cities: tuple[str, ...]
    share: float  # share of people and customers based in this country
    name_pool: str  # key in FIRST_NAMES / LAST_NAMES
    language: str | None  # language skill everyone based there has


COUNTRIES = [
    CountryRef("FR", "France", "FR", ("Paris", "Lyon"), 0.35, "fr", "French"),
    CountryRef("GB", "United Kingdom", "UKI", ("London",), 0.12, "en", None),
    CountryRef("IE", "Ireland", "UKI", ("Dublin",), 0.03, "en", None),
    CountryRef("DE", "Germany", "DACH", ("Munich", "Berlin"), 0.14, "de", "German"),
    CountryRef("AT", "Austria", "DACH", ("Vienna",), 0.02, "de", "German"),
    CountryRef("CH", "Switzerland", "DACH", ("Zurich",), 0.04, "de", "German"),
    CountryRef("US", "United States", "NA", ("New York", "San Francisco"), 0.15, "en", None),
    CountryRef("CA", "Canada", "NA", ("Montreal", "Toronto"), 0.05, "en", None),
    CountryRef("SG", "Singapore", "APAC", ("Singapore",), 0.05, "sg", None),
    CountryRef("JP", "Japan", "APAC", ("Tokyo",), 0.03, "jp", "Japanese"),
    CountryRef("AU", "Australia", "APAC", ("Sydney",), 0.02, "en", None),
]

# Skills: (name, category, description). The description is what a reader, or a model,
# uses to decide whether a free-text need matches the skill.
FORECASTING = "Forecasting"

SKILLS = [
    (
        "Retrieval-augmented generation",
        "modelling",
        "Assistants that answer from company documents: chunking, retrieval, citations.",
    ),
    (
        "Agent design",
        "modelling",
        "Assistants that call tools and chain several steps to complete a task.",
    ),
    (
        "LLM fine-tuning",
        "modelling",
        "Adapting a language model to a domain: data preparation, training runs, distillation.",
    ),
    (
        "LLM evaluation",
        "modelling",
        "Test sets, automatic judges and human review to measure answer quality.",
    ),
    (
        "Prompt engineering",
        "modelling",
        "Instructions, structured outputs and examples that make model behaviour reliable.",
    ),
    (
        FORECASTING,
        "modelling",
        "Demand, load or sales prediction from historical data: seasonality, trends, anomalies.",
    ),
    (
        "Classical machine learning",
        "modelling",
        "Models on tabular data: gradient boosting, regression, classification.",
    ),
    (
        "Computer vision",
        "modelling",
        "Image and video models: detection, segmentation, visual inspection.",
    ),
    (
        "Document AI",
        "modelling",
        "OCR, layout understanding and data extraction from scanned documents and forms.",
    ),
    ("Speech and audio", "modelling", "Transcription, voice agents, call analytics."),
    (
        "Code generation",
        "modelling",
        "Coding assistants, code search and developer tooling built on language models.",
    ),
    ("Python backend", "engineering", "APIs and services in Python: FastAPI, async, testing."),
    ("Data engineering", "engineering", "Pipelines, warehouses, SQL modelling, data quality."),
    ("MLOps", "engineering", "Model serving, monitoring and CI/CD for machine learning."),
    (
        "On-premise deployment",
        "engineering",
        "Installing models in customer data centres: Kubernetes, air-gapped environments.",
    ),
    (
        "Cloud infrastructure",
        "engineering",
        "AWS, Azure or GCP: networking, identity, infrastructure as code.",
    ),
    (
        "GPU inference optimisation",
        "engineering",
        "Throughput and latency tuning: quantisation, batching, serving engines.",
    ),
    ("Vector search", "engineering", "Embedding indexes, hybrid search, relevance tuning."),
    ("Frontend engineering", "engineering", "Web interfaces for demos and internal tools."),
    (
        "Security and compliance",
        "engineering",
        "Data protection, access control, audits, regulated environments.",
    ),
    (
        "Use-case discovery",
        "consulting",
        "Scoping projects, gathering requirements and prioritising use cases in workshops.",
    ),
    (
        "Solution architecture",
        "consulting",
        "End-to-end design of an AI system and its integration with existing software.",
    ),
    (
        "Technical pre-sales",
        "consulting",
        "Demos, proofs of concept and answers to technical questions during a sale.",
    ),
    (
        "Executive communication",
        "consulting",
        "Presenting to senior leadership, steering committees, business cases.",
    ),
    (
        "Project management",
        "consulting",
        "Planning, risk tracking and delivery of multi-month engagements.",
    ),
    (
        "Training and enablement",
        "consulting",
        "Teaching customer teams to build and run AI systems themselves.",
    ),
    ("Financial services", "industry", "Banking, insurance, asset management."),
    ("Energy and utilities", "industry", "Power grids, oil and gas, water, renewables."),
    ("Manufacturing", "industry", "Industrial production, supply chain, quality control."),
    ("Retail and consumer goods", "industry", "Stores, e-commerce, pricing, assortment."),
    (
        "Public sector and defence",
        "industry",
        "Government, defence, sovereign and classified environments.",
    ),
    ("Healthcare and life sciences", "industry", "Hospitals, pharma, medical data."),
    ("French", "language", "Professional working proficiency in French."),
    ("German", "language", "Professional working proficiency in German."),
    ("Japanese", "language", "Professional working proficiency in Japanese."),
]


@dataclass(frozen=True)
class JobTitleRef:
    """A job title, how common it is, and the seniorities and skills that go with it."""

    title: str
    share: float  # share of the people holding this title
    seniorities: dict[str, float]  # seniority -> weight
    skill_mix: dict[str, float]  # skill category -> weight when drawing skills


JOB_TITLES = [
    JobTitleRef(
        "Forward Deployed ML Engineer",
        0.45,
        {"junior": 0.25, "mid": 0.45, "senior": 0.25, "principal": 0.05},
        {"modelling": 0.50, "engineering": 0.35, "industry": 0.10, "consulting": 0.05},
    ),
    JobTitleRef(
        "Forward Deployed AI Engineer, Technical Lead",
        0.10,
        {"senior": 0.60, "principal": 0.40},
        {"modelling": 0.35, "engineering": 0.30, "consulting": 0.20, "industry": 0.15},
    ),
    JobTitleRef(
        "Applied AI Engineer, Prototyping",
        0.15,
        {"junior": 0.20, "mid": 0.50, "senior": 0.30},
        {"modelling": 0.45, "engineering": 0.40, "consulting": 0.10, "industry": 0.05},
    ),
    JobTitleRef(
        "AI Solution Architect",
        0.18,
        {"mid": 0.35, "senior": 0.45, "principal": 0.20},
        {"engineering": 0.45, "consulting": 0.25, "modelling": 0.20, "industry": 0.10},
    ),
    JobTitleRef(
        "AI Deployment Strategist",
        0.12,
        {"junior": 0.15, "mid": 0.40, "senior": 0.35, "principal": 0.10},
        {"consulting": 0.50, "industry": 0.35, "modelling": 0.15},
    ),
]

# Per seniority: weights of skill levels 1, 2 and 3, and the range of years of experience.
SKILL_LEVEL_WEIGHTS = {
    "junior": (0.60, 0.35, 0.05),
    "mid": (0.30, 0.50, 0.20),
    "senior": (0.15, 0.45, 0.40),
    "principal": (0.05, 0.35, 0.60),
}
YEARS_OF_EXPERIENCE = {"junior": (1, 2), "mid": (3, 6), "senior": (7, 11), "principal": (12, 18)}

FIRST_NAMES = {
    "fr": [
        "Camille",
        "Léa",
        "Chloé",
        "Manon",
        "Inès",
        "Sarah",
        "Julie",
        "Clara",
        "Anaïs",
        "Élise",
        "Lucas",
        "Hugo",
        "Louis",
        "Théo",
        "Antoine",
        "Maxime",
        "Julien",
        "Romain",
        "Mehdi",
        "Quentin",
    ],
    "en": [
        "Emma",
        "Olivia",
        "Grace",
        "Hannah",
        "Zoe",
        "Aisha",
        "Megan",
        "Naomi",
        "Ruth",
        "Maya",
        "James",
        "Oliver",
        "Daniel",
        "Ethan",
        "Noah",
        "Liam",
        "Samuel",
        "Ryan",
        "Omar",
        "Marcus",
    ],
    "de": [
        "Anna",
        "Lena",
        "Laura",
        "Julia",
        "Katharina",
        "Sophie",
        "Johanna",
        "Nina",
        "Miriam",
        "Elif",
        "Lukas",
        "Jonas",
        "Felix",
        "Maximilian",
        "Paul",
        "Leon",
        "Tobias",
        "Florian",
        "Stefan",
        "Emre",
    ],
    "sg": [
        "Wei Ling",
        "Hui Min",
        "Jia Hui",
        "Siti",
        "Nurul",
        "Kavitha",
        "Xin Yi",
        "Aishah",
        "Li Ting",
        "Rachel",
        "Jun Wei",
        "Wei Jie",
        "Zhi Hao",
        "Arjun",
        "Ravi",
        "Hafiz",
        "Kai",
        "Jia Jun",
        "Faizal",
        "Darren",
    ],
    "jp": [
        "Yui",
        "Aoi",
        "Sakura",
        "Haruka",
        "Misaki",
        "Nanami",
        "Rin",
        "Mio",
        "Ayaka",
        "Kana",
        "Haruto",
        "Yuto",
        "Sota",
        "Ren",
        "Kaito",
        "Daiki",
        "Takumi",
        "Shota",
        "Kenta",
        "Naoki",
    ],
}

LAST_NAMES = {
    "fr": [
        "Martin",
        "Bernard",
        "Dubois",
        "Moreau",
        "Laurent",
        "Lefebvre",
        "Roux",
        "Fournier",
        "Girard",
        "Bonnet",
        "Lambert",
        "Fontaine",
        "Rousseau",
        "Blanc",
        "Faure",
        "Mercier",
        "Benali",
        "Nguyen",
        "Diallo",
        "Perrin",
    ],
    "en": [
        "Smith",
        "Jones",
        "Taylor",
        "Brown",
        "Wilson",
        "Evans",
        "Walker",
        "Wright",
        "Thompson",
        "Hughes",
        "Patel",
        "Khan",
        "Murphy",
        "Kelly",
        "Johnson",
        "Miller",
        "Davis",
        "Garcia",
        "Anderson",
        "Campbell",
    ],
    "de": [
        "Müller",
        "Schmidt",
        "Schneider",
        "Fischer",
        "Weber",
        "Meyer",
        "Wagner",
        "Becker",
        "Hoffmann",
        "Schulz",
        "Koch",
        "Richter",
        "Klein",
        "Wolf",
        "Neumann",
        "Braun",
        "Krüger",
        "Huber",
        "Keller",
        "Yilmaz",
    ],
    "sg": [
        "Tan",
        "Lim",
        "Lee",
        "Ng",
        "Wong",
        "Goh",
        "Chua",
        "Teo",
        "Ong",
        "Koh",
        "Chan",
        "Yeo",
        "Rahman",
        "Ismail",
        "Kumar",
        "Singh",
        "Nair",
        "Ho",
        "Low",
        "Chong",
    ],
    "jp": [
        "Sato",
        "Suzuki",
        "Takahashi",
        "Tanaka",
        "Watanabe",
        "Ito",
        "Yamamoto",
        "Nakamura",
        "Kobayashi",
        "Kato",
        "Yoshida",
        "Yamada",
        "Sasaki",
        "Matsumoto",
        "Inoue",
        "Kimura",
        "Hayashi",
        "Shimizu",
        "Mori",
        "Ikeda",
    ],
}

# Customer names are a coined word followed by a word that fits the industry.
CUSTOMER_PREFIXES = [
    "Velmora",
    "Quentis",
    "Brisane",
    "Nordvale",
    "Mirevo",
    "Lunaris",
    "Soltane",
    "Brennick",
    "Davrin",
    "Ilmari",
    "Zelmar",
    "Corvane",
    "Estrel",
    "Ostrane",
    "Pelmont",
    "Radvik",
    "Sylvara",
    "Ulverton",
    "Varnell",
    "Wexmoor",
    "Yarrowby",
    "Aldermere",
    "Calvane",
    "Dunmark",
    "Elbrun",
    "Garonde",
    "Jorvale",
    "Kestane",
    "Marvane",
    "Novarre",
    "Peldane",
    "Rivaux",
    "Sandmoor",
    "Umbrel",
    "Vestane",
    "Arlesco",
    "Bevrin",
    "Castellane",
    "Dorvale",
    "Fenmark",
]
INDUSTRY_SUFFIXES = {
    "Financial services": ("Bank", "Assurance", "Capital"),
    "Energy and utilities": ("Energy", "Power", "Utilities"),
    "Manufacturing": ("Industries", "Motors", "Aerospace"),
    "Retail and consumer goods": ("Retail", "Foods", "Brands"),
    "Public sector and defence": ("Agency", "Authority"),
    "Healthcare and life sciences": ("Health", "Pharma", "Biosciences"),
}

# App users: (full name, role, region). Emails use the reserved example.com domain.
STAFFING_MANAGER = "Sofia Lindqvist"
LEADERSHIP = "Marc Aubry"
ACCOUNT_LEADS = {
    "FR": ("Claire Vasseur", "Nicolas Perret"),
    "UKI": ("Helen Marsh", "Tom Gallagher"),
    "DACH": ("Katrin Vogel", "Matthias Engel"),
    "NA": ("Rachel Stein", "Andre Coleman"),
    "APAC": ("Mei Lin Chua", "Kenji Arai"),
}

# Fictional work predating the calendar. Give the profile reviewer evidence
# beyond skill labels without drawing more random numbers and moving bookings.
EXPERIENCE = {
    "Retrieval-augmented generation": "Linked support answers to passages in product manuals.",
    "Agent design": "Connected a service assistant to order tracking and escalation tools.",
    "LLM fine-tuning": "Adapted a small model to classify replies in a contact centre.",
    "LLM evaluation": "Built a bilingual test set for customer service with human reviewers.",
    "Prompt engineering": "Made a claims assistant return validated fields for each case.",
    "Classical machine learning": "Modelled customer churn from subscription histories.",
    "Computer vision": "Detected surface defects in images from an assembly line.",
    "Document AI": "Extracted line items and totals from scanned supplier invoices.",
    "Speech and audio": "Transcribed multilingual calls and separated speakers for review.",
    "Code generation": "Built a code search tool for a team migrating legacy services.",
    "Python backend": "Built an asynchronous API for long-running document processing jobs.",
    "Data engineering": "Reconciled store transactions with daily inventory snapshots.",
    "MLOps": "Set up canary releases and drift monitoring for a pricing model.",
    "On-premise deployment": "Deployed a language model in an offline customer data centre.",
    "Cloud infrastructure": "Set up isolated cloud environments for model evaluation.",
    "GPU inference optimisation": "Tuned batching to cut latency during peak chat traffic.",
    "Vector search": "Combined keyword and semantic search for a parts catalogue.",
    "Frontend engineering": "Built a review interface for low-confidence invoice fields.",
    "Security and compliance": "Mapped document access rights to internal search results.",
    "Use-case discovery": "Ran workshops to prioritise automation opportunities in operations.",
    "Solution architecture": "Designed the integration of a knowledge assistant with a CRM.",
    "Technical pre-sales": "Prototyped document search for a prospective customer.",
    "Executive communication": "Presented a pilot business case to a steering committee.",
    "Project management": "Coordinated a staged rollout across three business units.",
    "Training and enablement": "Taught support teams to review and improve model answers.",
    "Financial services": "Worked with insurance adjusters on claims intake.",
    "Energy and utilities": "Worked with grid operators on daily metering reports.",
    "Manufacturing": "Helped factory planners identify production bottlenecks.",
    "Retail and consumer goods": "Helped buyers review stock levels across stores.",
    "Public sector and defence": "Worked with municipal teams on public service enquiries.",
    "Healthcare and life sciences": "Helped hospital administrators organise referrals.",
}
