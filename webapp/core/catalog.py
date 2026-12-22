ECONOMY_SECTIONS = (
    ("about", "About"),
    ("services", "Services"),
    ("achievements", "Achievements"),
    ("gallery", "Gallery"),
    ("contact", "Contact"),
    ("custom", "Custom text"),
)
ECONOMY_SECTION_SLUGS = frozenset(slug for slug, _ in ECONOMY_SECTIONS)
MAX_ECONOMY_SECTIONS = 5
MAX_SECTION_TITLE_LENGTH = 100
LEGACY_ECONOMY_TEXT_SECTION_SLUGS = frozenset({"about", "services", "achievements"})
ECONOMY_TEXT_SECTION_SLUGS = LEGACY_ECONOMY_TEXT_SECTION_SLUGS | {"contact"}
MAX_SECTION_TEXT_LENGTH = 2000
ECONOMY_APPEARANCE_PRESETS = (
    ("template-default", "Template default"),
    ("forest", "Forest"),
    ("warm", "Warm"),
)
DEFAULT_ECONOMY_APPEARANCE = "template-default"


TEMPLATES = (
    {
        "slug": "professional-classic",
        "name": "Professional Classic",
        "category": "Professional",
        "example_title": "Avery Taylor",
        "example_subtitle": "Consultant",
        "example_description": "A place to introduce your experience and work.",
        "style": "professional-classic",
    },
    {
        "slug": "professional-modern",
        "name": "Professional Modern",
        "category": "Professional",
        "example_title": "Avery Taylor",
        "example_subtitle": "Consultant",
        "example_description": "A place to introduce your experience and work.",
        "style": "professional-modern",
    },
    {
        "slug": "business-classic",
        "name": "Business Classic",
        "category": "Business",
        "example_title": "Your Business",
        "example_subtitle": "Local business",
        "example_description": "A place to tell visitors about your business.",
        "style": "business-classic",
    },
    {
        "slug": "business-modern",
        "name": "Business Modern",
        "category": "Business",
        "example_title": "Your Business",
        "example_subtitle": "Local business",
        "example_description": "A place to tell visitors about your business.",
        "style": "business-modern",
    },
    {
        "slug": "general-simple",
        "name": "General Simple",
        "category": "General",
        "example_title": "Your Topic",
        "example_subtitle": "",
        "example_description": "A place to share information about your topic.",
        "style": "general-simple",
    },
)


def find_template(slug: str) -> dict[str, str] | None:
    return next((item for item in TEMPLATES if item["slug"] == slug), None)
