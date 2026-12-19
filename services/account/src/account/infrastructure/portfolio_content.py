# ruff: noqa: E501, RUF001
"""The portfolio's content (French and English). Served only with a valid link token: see `GET /meta/portfolio`.

It lives on the server, not in the web bundle, so that it cannot be read without the link.
"""

from __future__ import annotations

from typing import Any

I18N: dict[str, dict[str, Any]] = {
    "fr": {
        "role": "Ingénieur logiciel et IA",
        "availability": "Freelance et temps plein · disponible à partir de mars 2027",
        "title": "Expert en agents IA, web scraping et pipelines de données Airflow.",
        "intro": "Plus de 10 ans d'expérience en backends Python. Je conçois des systèmes "
        "multi-agents avec Google ADK et MCP, je construis du scraping à grande échelle "
        "et des pipelines Airflow pour la veille média, et je transforme des preuves de "
        "concept IA en solutions maintenables en production. Autonome, je monte vite en "
        "charge, pour un sprint de deux semaines comme pour une mission longue.",
        "where": "Paris · télétravail hybride ou à distance",
        "contact": "Me contacter",
        "contactSoon": "Les coordonnées seront publiées ici.",
        "linkedin": "LinkedIn",
        "factsTitle": "En chiffres",
        "facts": {
            "years": {"value": "10+", "label": "ans d'expérience"},
            "crawlers": {
                "value": "−60 %",
                "label": "de maintenance des crawlers après migration vers Scrapy et Airflow",
            },
            "spiders": {"value": "20+", "label": "spiders configurés sans code depuis une interface web"},
        },
        "certTitle": "Certifications",
        "certs": {
            "cca": {
                "name": "Claude Certified Architect – Foundations (CCA-F)",
                "text": "Anthropic · 2026 · conception de solutions avec Claude et Claude Code",
            },
            "fastapi": {"name": "FastAPI", "text": "Udemy · 2025"},
            "terraform": {"name": "Terraform for AWS", "text": "Udemy"},
            "pytest": {"name": "Python and Pytest automation frameworks", "text": "Udemy"},
            "ml": {"name": "Machine learning, data science, OpenCV", "text": "LinkedIn Learning"},
        },
        "servicesTitle": "Ce que je fais",
        "services": {
            "web": {
                "title": "Backends et API",
                "text": "API REST FastAPI, microservices, migration de monolithes, "
                "temps réel, tests (TDD), CI/CD et observabilité.",
            },
            "scraping": {
                "title": "Web scraping à grande échelle",
                "text": "Frameworks Scrapy configurables sans code, crawlers "
                "fiables et observables, normalisation des données "
                "collectées.",
            },
            "pipelines": {
                "title": "Pipelines de données Airflow",
                "text": "DAG dynamiques générés depuis la configuration, "
                "contrôles de qualité, alertes d'échec et exports "
                "multi-formats (CSV, DOCX, PPTX, PDF).",
            },
            "agents": {
                "title": "Agents IA, MCP et multi-agents (Google ADK)",
                "text": "Orchestrateurs multi-agents, serveurs MCP, RAG, détection "
                "d'intention, extraction déterministe et développement "
                "test-first avec Claude Code.",
            },
        },
        "stackTitle": "Stack",
        "stackCore": "Cœur de stack",
        "stackIntro": "Les outils que j'utilise tous les jours en production.",
        "skillGroups": {
            "languages": "Langages",
            "frameworks": "Frameworks",
            "data": "Données",
            "cloud": "Cloud & DevOps",
            "architecture": "API et architecture",
            "ai": "IA et automatisation",
        },
        "valueTitle": "Ce que j'apporte",
        "value": {
            "reliable": {
                "title": "Des résultats fiables",
                "text": "Extraction déterministe et tests automatiques : la même "
                "entrée donne toujours la même sortie.",
            },
            "cost": {
                "title": "Moins de maintenance, moins de coûts",
                "text": "Environ 60 % de maintenance des crawlers en moins, et des "
                "coûts cloud de développement réduits et suivis.",
            },
            "autonomy": {
                "title": "Des équipes autonomes",
                "text": "Des outils sans code (builder de spiders, DAG dynamiques) "
                "pour que les équipes métier avancent seules.",
            },
            "prod": {
                "title": "Des projets IA qui arrivent en production",
                "text": "Des preuves de concept transformées en solutions sécurisées, "
                "surveillées et maintenables.",
            },
        },
        "builtTitle": "Ce que j'ai construit",
        "current": "En cours",
        "showMore": "Voir {{count}} réalisations de plus",
        "showLess": "Réduire",
        "timelineHint": "Cliquez sur une étape pour voir le détail du poste.",
        "seeDetail": "Voir le détail",
        "nextRole": "Poste suivant",
        "prevRole": "Poste précédent",
        "timelineLabel": "Parcours professionnel",
        "journeyTitle": "Expérience",
        "journey": {
            "lexis": {
                "period": "Juin 2026 – aujourd'hui",
                "role": "Ingénieur IA",
                "text": "Assistant IA multi-agents de Protégé, la solution d'IA "
                "juridique de LexisNexis, pour les professionnels du droit.",
                "highlights": ["Google ADK", "Extraction déterministe", "6 pipelines suivis"],
                "built": [
                    "Un orchestrateur multi-agents Google ADK, avec un "
                    "correctif remonté au projet, une meilleure gestion "
                    "d'erreurs et la validation des skills.",
                    "Une extraction déterministe des métadonnées de documents "
                    "juridiques : le même document donne toujours le même "
                    "résultat, couvert par des tests.",
                    "Une plateforme sécurisée, des notifications de "
                    "déploiement et d'échec dans Teams sur 6 pipelines, et des "
                    "coûts cloud de développement réduits et suivis.",
                    "Un prototype d'agent d'analyse de bugs et une base de "
                    "connaissances permanente pour que le modèle apprenne des "
                    "tâches déjà réalisées.",
                ],
            },
            "rexel": {
                "period": "Jan. – mars 2026",
                "role": "Développeur Python IA",
                "text": "Projet Email GPT : automatiser le traitement de la boîte "
                "mail commerciale d'un distributeur mondial de solutions "
                "électriques.",
                "highlights": ["API + MCP", "Détection d'intention", "Azure"],
                "built": [
                    "Une API REST autour d'un workflow LLM qui traite les e-mails commerciaux entrants.",
                    "Un serveur MCP qui expose ce workflow à des agents IA externes.",
                    "Un moteur de détection d'intention (devis, commande, "
                    "information) et la génération de brouillons de devis et "
                    "de bons de commande, pour réduire le traitement manuel.",
                    "Le déploiement et le suivi sur Azure (Azure DevOps, Application Insights).",
                ],
            },
            "aday": {
                "period": "Juil. 2021 – janv. 2026",
                "role": "Développeur Python senior, seul responsable du backend",
                "text": "PME française de veille et de monitoring média : j'ai porté "
                "tout le backend, de la fonctionnalité à la production.",
                "highlights": ["−60 % de maintenance", "20+ spiders sans code", "DAG dynamiques"],
                "built": [
                    "Une migration des crawlers Node.js/Apify vers Python, "
                    "Scrapy et Airflow : environ 60 % de maintenance en moins, "
                    "plus de fiabilité et d'observabilité.",
                    "Un framework Scrapy configurable depuis une interface web "
                    ": les équipes ajoutent plus de 20 spiders sans "
                    "intervention technique.",
                    "Des DAG Airflow générés dynamiquement, qui suppriment le "
                    "code répétitif et le temps de configuration des pipelines.",
                    "Une API REST sur une base de journalistes et d'auteurs de "
                    "presse, et un moteur d'export multilingue (CSV, DOCX, "
                    "PPTX, PDF) utilisé chaque jour par les clients.",
                ],
            },
        },
        "educationTitle": "Formation et langues",
        "education": {
            "ifi": "2017–2018 · Master recherche Systèmes intelligents et multimédia · "
            "Université nationale du Vietnam",
            "edhec": "2013–2015 · Master professionnel Génie logiciel · Groupe Edhec",
            "licence": "2012–2013 · Licence Génie logiciel · Groupe Edhec",
            "bts": "2009–2011 · BTS Développement d'applications · HEC La Roche",
        },
        "languages": "Français : langue maternelle · Anglais : avancé (B2/C1), écrit et oral professionnel",
        "bookTitle": "Réserver un appel",
        "bookHeading": "Réservez un créneau de découverte",
        "bookText": "Choisissez un horaire qui vous convient : nous échangeons sur votre besoin, "
        "le périmètre et le calendrier. L'agenda s'ouvre sur Calendly dans un nouvel "
        "onglet.",
        "bookButton": "Réserver sur Calendly",
        "nav": {"expertise": "Expertise", "value": "Valeur", "experience": "Expérience", "skills": "Stack"},
        "mailSubject": "Mission freelance : prise de contact",
        "ctaTitle": "Un projet en tête ?",
        "ctaText": "Décrivez votre besoin en quelques lignes : je réponds avec une proposition de périmètre.",
        "back": "Retour à Gnango",
    },
    "en": {
        "role": "Software and AI engineer",
        "availability": "Freelance and full time · available from March 2027",
        "title": "Expert in AI agents, web scraping and Airflow data pipelines.",
        "intro": "Over 10 years of experience building Python backends. I design multi-agent "
        "systems with Google ADK and MCP, run large-scale scraping and Airflow pipelines "
        "for media monitoring, and turn AI proofs of concept into maintainable production "
        "solutions. Autonomous and quick to ramp up, for a two-week sprint or a long "
        "mission.",
        "where": "Paris · hybrid or remote",
        "contact": "Get in touch",
        "contactSoon": "Contact details will be published here.",
        "linkedin": "LinkedIn",
        "factsTitle": "In numbers",
        "facts": {
            "years": {"value": "10+", "label": "years of experience"},
            "crawlers": {"value": "−60 %", "label": "crawler maintenance after moving to Scrapy and Airflow"},
            "spiders": {"value": "20+", "label": "spiders configured with no code from a web builder"},
        },
        "certTitle": "Certifications",
        "certs": {
            "cca": {
                "name": "Claude Certified Architect – Foundations (CCA-F)",
                "text": "Anthropic · 2026 · designing solutions with Claude and Claude Code",
            },
            "fastapi": {"name": "FastAPI", "text": "Udemy · 2025"},
            "terraform": {"name": "Terraform for AWS", "text": "Udemy"},
            "pytest": {"name": "Python and Pytest automation frameworks", "text": "Udemy"},
            "ml": {"name": "Machine learning, data science, OpenCV", "text": "LinkedIn Learning"},
        },
        "servicesTitle": "What I do",
        "services": {
            "web": {
                "title": "Backends and APIs",
                "text": "FastAPI REST APIs, microservices, monolith migration, real "
                "time, tests (TDD), CI/CD and observability.",
            },
            "scraping": {
                "title": "Large-scale web scraping",
                "text": "No-code configurable Scrapy frameworks, reliable and "
                "observable crawlers, normalisation of collected data.",
            },
            "pipelines": {
                "title": "Airflow data pipelines",
                "text": "Dynamic DAGs generated from configuration, quality "
                "checks, failure alerts and multi-format exports (CSV, "
                "DOCX, PPTX, PDF).",
            },
            "agents": {
                "title": "AI agents, MCP and multi-agent systems (Google ADK)",
                "text": "Multi-agent orchestrators, MCP servers, RAG, intent "
                "detection, deterministic extraction and test-first "
                "development with Claude Code.",
            },
        },
        "stackTitle": "Stack",
        "stackCore": "Core stack",
        "stackIntro": "The tools I use every day in production.",
        "skillGroups": {
            "languages": "Languages",
            "frameworks": "Frameworks",
            "data": "Data",
            "cloud": "Cloud & DevOps",
            "architecture": "APIs and architecture",
            "ai": "AI and automation",
        },
        "valueTitle": "The value I bring",
        "value": {
            "reliable": {
                "title": "Reliable results",
                "text": "Deterministic extraction and automated tests: the same "
                "input always gives the same output.",
            },
            "cost": {
                "title": "Less maintenance, lower costs",
                "text": "About 60% less crawler maintenance, and reduced, tracked development cloud costs.",
            },
            "autonomy": {
                "title": "Autonomous teams",
                "text": "No-code tools (spider builder, dynamic DAGs) so business teams move on their own.",
            },
            "prod": {
                "title": "AI projects that reach production",
                "text": "Proofs of concept turned into secured, monitored and maintainable solutions.",
            },
        },
        "builtTitle": "What I built",
        "current": "Current",
        "showMore": "Show {{count}} more achievements",
        "showLess": "Show less",
        "timelineHint": "Click a step to see the details of the role.",
        "seeDetail": "See details",
        "nextRole": "Next role",
        "prevRole": "Previous role",
        "timelineLabel": "Career timeline",
        "journeyTitle": "Experience",
        "journey": {
            "lexis": {
                "period": "Jun 2026 – today",
                "role": "AI engineer",
                "text": "Multi-agent AI assistant of Protégé, LexisNexis' legal AI "
                "solution, for legal professionals.",
                "highlights": ["Google ADK", "Deterministic extraction", "6 monitored pipelines"],
                "built": [
                    "A Google ADK multi-agent orchestrator, with a fix "
                    "contributed upstream, better error handling and skills "
                    "validation.",
                    "Deterministic metadata extraction from legal documents: "
                    "the same document always gives the same result, covered "
                    "by tests.",
                    "A secured platform, deployment and failure notifications "
                    "in Teams across 6 pipelines, and reduced, tracked "
                    "development cloud costs.",
                    "A bug-analysis agent prototype and a permanent knowledge "
                    "base so the model learns from tasks already done.",
                ],
            },
            "rexel": {
                "period": "Jan – Mar 2026",
                "role": "Python AI developer",
                "text": "Email GPT project: automating the sales mailbox of a global "
                "electrical-solutions distributor.",
                "highlights": ["API + MCP", "Intent detection", "Azure"],
                "built": [
                    "A REST API around an LLM workflow that processes incoming sales emails.",
                    "An MCP server exposing that workflow to external AI agents.",
                    "An intent-detection engine (quote, order, information) "
                    "and automatic drafts of quotes and purchase orders, to "
                    "cut manual handling.",
                    "Deployment and monitoring on Azure (Azure DevOps, Application Insights).",
                ],
            },
            "aday": {
                "period": "Jul 2021 – Jan 2026",
                "role": "Senior Python developer, sole owner of the backend",
                "text": "French media-monitoring SME: I owned the whole backend, from feature to production.",
                "highlights": ["−60% maintenance", "20+ no-code spiders", "Dynamic DAGs"],
                "built": [
                    "A migration of the crawlers from Node.js/Apify to Python, "
                    "Scrapy and Airflow: about 60% less maintenance, more "
                    "reliability and observability.",
                    "A Scrapy framework configurable from a web interface: "
                    "operations teams add 20+ spiders without technical help.",
                    "Dynamically generated Airflow DAGs that remove repetitive "
                    "code and pipeline configuration time.",
                    "A REST API over a database of journalists and press "
                    "authors, and a multilingual export engine (CSV, DOCX, "
                    "PPTX, PDF) used daily by customers.",
                ],
            },
        },
        "educationTitle": "Education and languages",
        "education": {
            "ifi": "2017–2018 · Research Master's in Intelligent Systems and Multimedia "
            "· Vietnam National University",
            "edhec": "2013–2015 · Professional Master's in Software Engineering · Edhec Group",
            "licence": "2012–2013 · Bachelor's in Software Engineering · Edhec Group",
            "bts": "2009–2011 · Associate degree in Application Development · HEC La Roche",
        },
        "languages": "French: native · English: advanced (B2/C1), professional written and spoken",
        "bookTitle": "Book a call",
        "bookHeading": "Book a discovery call",
        "bookText": "Pick a time that suits you: we talk about your need, the scope and the "
        "schedule. The calendar opens on Calendly in a new tab.",
        "bookButton": "Book on Calendly",
        "nav": {"expertise": "Expertise", "value": "Value", "experience": "Experience", "skills": "Stack"},
        "mailSubject": "Freelance project: getting in touch",
        "ctaTitle": "A project in mind?",
        "ctaText": "Describe your need in a few lines: I reply with a proposed scope.",
        "back": "Back to Gnango",
    },
}

DATA: dict[str, Any] = {
    "linkedin": "https://www.linkedin.com/in/ange-sohone/",
    "heroTech": ["Google ADK", "MCP", "Airflow", "Scrapy", "FastAPI", "Claude Code"],
    "core": [
        "Python",
        "FastAPI",
        "Google ADK",
        "Scrapy",
        "Airflow",
        "MCP",
        "Claude Code",
        "PostgreSQL",
        "Docker",
        "AWS",
        "Azure DevOps",
        "Kubernetes",
        "RAG",
        "Multi-agents",
    ],
    "skills": {
        "languages": ["Python", "SQL", "C# / .NET", "TypeScript", "IronPython"],
        "frameworks": ["FastAPI", "Google ADK", "Scrapy", "Selenium", "Playwright", "Pytest", "React"],
        "data": ["Airflow", "PostgreSQL", "SQLAlchemy", "SQLModel", "Redis", "Elasticsearch"],
        "cloud": [
            "AWS",
            "Azure DevOps",
            "Docker",
            "Kubernetes",
            "GitHub Actions",
            "OpenTelemetry",
            "SonarQube",
        ],
        "architecture": ["REST", "Microservices", "Pydantic", "MCP", "SignalR", "Open Banking (PSD2)"],
        "ai": ["Claude", "Claude Code", "Multi-agents", "Agents LLM", "RAG", "Intent detection"],
    },
    "jobs": [
        {
            "key": "lexis",
            "org": "LexisNexis",
            "stack": ["Python", "Google ADK", "MCP", ".NET", "SignalR", "React", "Azure DevOps"],
        },
        {
            "key": "rexel",
            "org": "Rexel",
            "stack": ["FastAPI", "FastMCP", "Redis", "Docker", "Azure", "GitHub Actions"],
        },
        {
            "key": "aday",
            "org": "Aday",
            "stack": ["Scrapy", "Airflow", "FastAPI", "Elasticsearch", "PostgreSQL", "Kubernetes", "Helm"],
        },
    ],
}
