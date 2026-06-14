# EF Report Portal

A financial reporting portal for EF, a financial planning firm serving high-net-worth families. The system replaces manual report preparation with structured data entry, automated calculations, and PDF generation.

## Overview

| Component | Description |
|-----------|-------------|
| Client Management | Store client profiles with accounts, liabilities, and trust details |
| Quarterly Reports | Draft workflow with snapshot data frozen at report creation |
| Automated Calculations | Real-time math following defined business rules |
| SACS Report | Cashflow bubble diagram (Inflow → Outflow → Private Reserve) |
| TCC Report | Net worth chart with retirement columns, trust, liabilities, and summary boxes |
| Export | PDF download with ZIP support and report history |

## Technology Stack

| Layer | Technology |
|-------|------------|
| Backend | FastAPI + SQLAlchemy + Alembic |
| Database | SQLite with WAL mode |
| PDF Generation | ReportLab |
| Frontend | HTML5, CSS3, Vanilla JavaScript |
| Validation | Pydantic v2 |
| Numeric Handling | Decimal with ROUND_HALF_UP |

## Installation

### Prerequisites

- Python 3.11+
- Git
- Node.js (optional, for frontend development server)

### Backend Setup

```bash
cd backend

# Create virtual environment
python -m venv venv

# Activate virtual environment
# On macOS/Linux:
source venv/bin/activate
# On Windows:
venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Copy environment configuration
cp .env.example .env

# Run database migrations
alembic upgrade head

# Start the FastAPI server
uvicorn app.main:app --reload


