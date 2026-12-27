autonomous-job-application/
├── .env
├── .env.example
├── .gitignore
├── requirements.txt
├── README.md
│
├── app/
│   ├── __init__.py
│   ├── main.py
│   │
│   ├── config.py
│   ├── logging_config.py
│   │
│   ├── db/
│   │   ├── __init__.py
│   │   ├── database.py
│   │   ├── models.py
│   │   └── repository.py
│   │
│   ├── telegram/
│   │   ├── __init__.py
│   │   ├── client.py
│   │   ├── listener.py
│   │   └── filters.py
│   │
│   ├── nlp/
│   │   ├── __init__.py
│   │   ├── schemas.py
│   │   ├── parser.py
│   │   └── prompts.py
│   │
│   ├── enrichment/
│   │   ├── __init__.py
│   │   ├── search.py
│   │   ├── scraper.py
│   │   └── contact_finder.py
│   │
│   ├── email/
│   │   ├── __init__.py
│   │   ├── composer.py
│   │   ├── sender.py
│   │   └── scheduler.py
│   │
│   └── services/
│       ├── __init__.py
│       ├── job_service.py
│       └── application_service.py
│
├── data/
│   ├── app.db
│   └── resume.pdf
│
├── logs/
│   └── application.log
│
└── tests/
    ├── __init__.py
    ├── test_parser.py
    ├── test_filters.py
    ├── test_repository.py
    └── test_scheduler.py