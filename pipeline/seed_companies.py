from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import SessionLocal, engine, ensure_schema
from app.models import Company, CompanyProfileLabel
from matching.profiler import suggest_labels

# Real, UAE-headquartered (or UAE-operating) companies spanning different
# vocabulary sectors, so each profile surfaces a different slice of tenders.
# Each description is a short, neutral, factual characterisation of the
# company's known business area -- not a quote or specific claim.
# (name, description, services): the service lines are taken from the
# description's own wording and are what tender matching uses.
UAE_COMPANIES = [
    (
        "DP World",
        "DP World is a Dubai-headquartered global logistics and port "
        "operator providing cargo terminal operations, maritime services, "
        "freight forwarding, and supply chain and distribution services "
        "across multiple international markets.",
        [
            "Cargo terminal operations",
            "Maritime services",
            "Freight forwarding",
            "Supply chain and distribution services",
        ],
    ),
    (
        "Depa Limited",
        "Depa Limited is a Dubai-based interior contracting group "
        "specialising in fit-out, joinery, and refurbishment construction "
        "services for hospitality, residential, and commercial building "
        "projects.",
        [
            "Interior fit-out",
            "Joinery",
            "Refurbishment construction services for hospitality, residential and commercial buildings",
        ],
    ),
    (
        "Finesse",
        "Finesse is a Dubai-headquartered IT systems integrator and "
        "software development consultancy providing cloud infrastructure, "
        "enterprise applications, and cybersecurity services to public and "
        "private sector clients.",
        [
            "IT systems integration",
            "Software development consultancy",
            "Cloud infrastructure",
            "Enterprise applications",
            "Cybersecurity services",
        ],
    ),
    (
        "VPS Healthcare",
        "VPS Healthcare is a UAE-based healthcare group operating hospitals "
        "and clinics, providing clinical and social care services including "
        "domiciliary and specialist care across the Gulf region.",
        [
            "Hospitals and clinics",
            "Clinical care services",
            "Social care services",
            "Domiciliary care",
            "Specialist care",
        ],
    ),
    (
        "Farnek",
        "Farnek is a Dubai-based facilities management company providing "
        "cleaning services, grounds maintenance, and integrated facilities "
        "management, energy, and sustainability consultancy services across "
        "the UAE.",
        [
            "Cleaning services",
            "Grounds maintenance",
            "Integrated facilities management",
            "Energy and sustainability consultancy",
        ],
    ),
    (
        "Masdar",
        "Masdar is an Abu Dhabi-based renewable energy and clean technology "
        "company developing solar and wind power projects, and providing "
        "decarbonisation and sustainability advisory services across "
        "international markets.",
        [
            "Solar power projects",
            "Wind power projects",
            "Renewable energy and clean technology",
            "Decarbonisation and sustainability advisory",
        ],
    ),
    (
        "Bee'ah",
        "Bee'ah is a Sharjah-based environmental services company providing "
        "waste management, recycling, and land remediation services, "
        "together with waste collection and environmental consultancy "
        "across the UAE.",
        [
            "Waste management",
            "Recycling",
            "Land remediation",
            "Waste collection",
            "Environmental consultancy",
        ],
    ),
    (
        "PwC Middle East",
        "PwC Middle East is a professional services firm operating across "
        "the Gulf region, providing audit, tax, accountancy, and management "
        "consultancy and advisory services to public and private sector "
        "clients.",
        [
            "Audit",
            "Tax",
            "Accountancy",
            "Management consultancy and advisory services",
        ],
    ),
    (
        "GEMS Education",
        "GEMS Education is a Dubai-headquartered private education group "
        "operating K-12 schools across the UAE, providing education and "
        "training delivery, curriculum development, and learning and "
        "development services.",
        [
            "K-12 schools",
            "Education and training delivery",
            "Curriculum development",
            "Learning and development services",
        ],
    ),
    (
        "FP7 McCann",
        "FP7 McCann is a Dubai-based creative and digital media agency "
        "providing advertising, marketing agency, branding, and design "
        "agency services for regional and international clients.",
        [
            "Advertising",
            "Marketing agency services",
            "Branding",
            "Design agency services",
        ],
    ),
]

# Fictional UK companies, one per group of tenders that the companies above
# don't sell into (school catering, school transport, tree works, building
# maintenance, ...). Invented so their service lists can't misstate what a
# real firm does; each description says so, so app users can tell.
# They were written to fit the tender pool, so they suit a demo but must not
# be used as evaluation profiles: they would flatter both rankers.
UK_DEMO_COMPANIES = [
    (
        "Larkfield School Kitchens",
        "Larkfield School Kitchens is a UK contract caterer serving primary "
        "schools, secondary schools and multi-academy trusts with freshly "
        "cooked school meals. Fictional company for demonstration.",
        [
            "School catering services",
            "Fresh school meals for primary and secondary schools",
            "Catering contracts for academy trusts",
            "Breakfast clubs and holiday meal provision",
            "School kitchen staffing and management",
        ],
    ),
    (
        "Wayfarer Passenger Transport",
        "Wayfarer Passenger Transport runs taxis, minibuses and accessible "
        "vehicles for councils and colleges, including home-to-school and "
        "social care transport. Fictional company for demonstration.",
        [
            "Home to school transport",
            "Taxi and MPV passenger transport",
            "Passenger assistants for pupils with special educational needs",
            "Social care transport",
            "Student transport and minibus services",
        ],
    ),
    (
        "Oakline Tree Care",
        "Oakline Tree Care is an arboricultural contractor working for "
        "councils and housing providers on highway, park and housing estate "
        "trees. Fictional company for demonstration.",
        [
            "Tree works",
            "Tree surgery and felling",
            "Highway tree maintenance",
            "Housing estate and park tree works",
            "Arboricultural surveys",
        ],
    ),
    (
        "Halden Building Services",
        "Halden Building Services maintains mechanical, electrical and life "
        "safety systems in colleges, universities and public buildings. "
        "Fictional company for demonstration.",
        [
            "Fire alarm maintenance",
            "Planned and reactive maintenance of mechanical plant",
            "Air conditioning and ventilation servicing",
            "Access control and door entry system maintenance",
            "Security and life safety systems servicing",
            "Building management systems",
        ],
    ),
    (
        "Ridgeway Roofing and Windows",
        "Ridgeway Roofing and Windows repairs and upgrades housing stock and "
        "public buildings for councils and housing associations. Fictional "
        "company for demonstration.",
        [
            "Roof refurbishment and re-roofing",
            "Replacement windows and doors",
            "Fire door replacement",
            "Painting and decorating",
            "Housing stock repairs",
        ],
    ),
    (
        "Cobalt Lantern Communications",
        "Cobalt Lantern Communications is a public relations and public "
        "affairs agency for universities, councils and public bodies. "
        "Fictional company for demonstration.",
        [
            "Public relations and media relations",
            "Public affairs",
            "Strategic communications",
            "Public awareness and advertising campaigns",
        ],
    ),
    (
        "Threadmark Heritage and Arts",
        "Threadmark Heritage and Arts designs and delivers heritage, arts "
        "and community programmes for councils, trusts and museums. "
        "Fictional company for demonstration.",
        [
            "Heritage interpretation and activity planning",
            "Community arts and cultural programmes",
            "Oral history and archiving projects",
            "Archaeological consultancy",
            "Community engagement and capacity building",
        ],
    ),
    (
        "Corbel Design and Engineering",
        "Corbel Design and Engineering is a multidisciplinary design "
        "consultancy for public building projects. Fictional company for "
        "demonstration.",
        [
            "Architectural design services",
            "Structural engineering",
            "Building services engineering (mechanical and electrical)",
            "Access consultancy",
            "Multidisciplinary design team services",
            "CDM principal designer",
        ],
    ),
    (
        "Fairplay Sports Surfaces",
        "Fairplay Sports Surfaces builds and refurbishes sports pitches, "
        "halls and tracks for schools, colleges and leisure providers. "
        "Fictional company for demonstration.",
        [
            "3G artificial grass pitches",
            "Sports hall flooring",
            "Athletics track surfacing",
            "Sports facility refurbishment",
            "Sports pitch floodlighting",
        ],
    ),
    (
        "Stillwater Support Services",
        "Stillwater Support Services delivers commissioned support services "
        "for councils, police and NHS trusts. Fictional company for "
        "demonstration.",
        [
            "Domestic abuse support and safe accommodation",
            "Victim support services",
            "Appropriate adult services",
            "Mental health assessment services",
            "Dementia support services",
            "Employee assistance programmes",
        ],
    ),
]

SEED_COMPANIES = UAE_COMPANIES + UK_DEMO_COMPANIES


def seed_companies(db: Session | None = None) -> list[tuple[str, object]]:
    """Create any missing seed company. For one that already exists, only
    fill in its services if it has none, so re-seeding never overwrites a
    profile someone has edited."""
    owns_session = db is None
    db = db or SessionLocal()
    created = []
    try:
        for name, description, services in SEED_COMPANIES:
            existing = db.scalar(select(Company).where(Company.name == name))
            if existing is not None:
                if not existing.services:
                    existing.services = list(services)
                created.append((existing.name, existing.id))
                continue

            company = Company(name=name, description=description, services=list(services))
            db.add(company)
            db.flush()

            suggestions = suggest_labels(description)
            for label_type, values in suggestions.items():
                for value in values:
                    db.add(
                        CompanyProfileLabel(
                            company_id=company.id,
                            label_type=label_type,
                            value=value,
                            suggested=True,
                            confirmed=True,
                        )
                    )
            created.append((company.name, company.id))
        db.commit()
    finally:
        if owns_session:
            db.close()
    return created


def main() -> None:
    ensure_schema(engine)
    companies = seed_companies()
    for name, company_id in companies:
        print(f"{name} ({company_id})")


if __name__ == "__main__":
    main()
