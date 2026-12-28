1. Core Task

Build a multi-agent AI application that solves a real problem in your department, teaching, or research, using LangGraph, MCP, Groq, and FastAPI, starting from the provided template.

2. Minimum Technical Requirements

[ ] Multi-Agent Graph: A LangGraph graph with at least two specialist agents and a router or supervisor.

[ ] MCP Server: At least one custom MCP server written by you, exposing at least two tools.

[ ] LLM Provider: Use Groq as the LLM provider, with the model name loaded from an environment variable.

[ ] API Endpoints: A FastAPI backend exposing /chat (or similar) and /health.

[ ] Safety & HITL: Input and output guardrails, plus human approval for any action that is hard to undo.

[ ] Session Memory: Per-session memory using a checkpointer.

[ ] Evaluation: At least 10 test cases with recorded results.

[ ] Security & Privacy: No secrets (API keys) in code and no real personal data (use anonymised or fictional data only).

3. Grading Rubric (100 Marks)

Criterion

Marks

Multi-agent design with LangGraph

20

Problem relevance and clarity

15

MCP server and tool design

15

Guardrails and responsible AI

15

Evaluation and results

15

FastAPI integration and code quality

10

Documentation, demo and presentation

10

Total

100

4. Expected Deliverables

[ ] Code (zip or GitHub link): app.py, MCP server file(s), requirements.txt, and README.md.

[ ] Colab Notebook: Installs, starts, and demonstrates the app.

[ ] Report (2–4 pages): Covers the problem, architecture diagram, agents and tools, guardrails and responsible-AI considerations, evaluation results, and limitations.

[ ] Demo Video (3–5 minutes): Shows the app answering real requests, including at least one blocked request.

[ ] Slides (5–6 slides): Short presentation deck.

5. Submission Guidelines

[ ] Name the archive: FDP2026_<TeamName>_<ShortTitle>.zip.

[ ] Include all team members' names and departments in README.md.

[ ] Ensure the Colab notebook runs top to bottom on a fresh runtime using only your Groq API key.

[ ] Remove all API keys and personal data before submitting.

[ ] Submit through the official channel and by the deadline announced by the coordinator.