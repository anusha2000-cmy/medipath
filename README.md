# MediPath

Multi-agent Graph RAG system for drug interaction checking. MediPath combines a knowledge graph of pharmacological data with specialized AI agents to resolve drug names, traverse interaction pathways, triage severity, generate explanations, and verify outputs against graph evidence.

## Architecture

```
User drugs → Drug Resolver → Graph Retriever → Graph Traversal
    → Severity Triage → Explanation → Verification → Report
```

| Component | Role |
|-----------|------|
| **Graph Builder** | Constructs the drug interaction knowledge graph from source data |
| **Graph Retriever** | Retrieves relevant subgraphs for RAG context |
| **Pattern Miner** | Discovers recurring interaction motifs |
| **Drug Resolver** | Normalizes user drug names to graph entities |
| **Graph Traversal** | Explores direct and indirect interaction paths |
| **Severity Triage** | Assigns clinical risk levels |
| **Explanation** | Generates human-readable summaries |
| **Verification** | Validates outputs against graph evidence |

## Project Structure

```
medipath/
├── backend/
│   ├── graph/          # Knowledge graph construction and retrieval
│   ├── agents/         # Multi-agent pipeline components
│   ├── api/            # FastAPI REST endpoints
│   ├── data/           # Data preprocessing
│   └── requirements.txt
├── frontend/           # React + Vite UI
├── notebooks/          # Jupyter notebooks for exploration
└── README.md
```

## Prerequisites

- Python 3.11+
- Node.js 18+
- npm

## Setup

### Backend

1. Create and activate a Python virtual environment:

   ```bash
   cd medipath
   python3 -m venv .venv
   source .venv/bin/activate   # macOS / Linux
   # .venv\Scripts\activate    # Windows
   ```

2. Install dependencies:

   ```bash
   pip install -r backend/requirements.txt
   ```

3. Configure LLM credentials in `.env` (see `.env.example`):

   **Gemini (recommended if you have a Google AI key):**
   ```bash
   LLM_PROVIDER=gemini
   GEMINI_API_KEY=your-key-here
   ```

   **Anthropic:**
   ```bash
   LLM_PROVIDER=anthropic
   ANTHROPIC_API_KEY=your-key-here
   ```

4. Run the API server:

   ```bash
   uvicorn backend.api.main:app --reload --app-dir .
   ```

   The API will be available at `http://localhost:8000`. Interactive docs at `http://localhost:8000/docs`.

### Frontend

1. Install dependencies:

   ```bash
   cd frontend
   npm install
   ```

2. Start the development server:

   ```bash
   npm run dev
   ```

   The UI will be available at `http://localhost:5173`.

## Development

- **Backend**: Skeleton modules with docstrings only — business logic not yet implemented.
- **Frontend**: Default Vite + React template — UI to be built out.
- **Notebooks**: Use `notebooks/` for data exploration and graph prototyping.

## License

TBD
