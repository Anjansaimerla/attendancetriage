"""LangGraph multi-agent orchestration for Attendance Risk & Advisor Triage."""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Any, Literal, Optional

from dotenv import load_dotenv
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool
from langchain_groq import ChatGroq
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition
from langgraph.types import interrupt

from mcp_client import MCPToolBridge

load_dotenv()

ANALYST_SYSTEM_PROMPT = (
    "You are the Attendance & Risk Analyst agent. "
    "You MUST use `get_attendance_status` for current attendance and `simulate_attendance_scenario` "
    "for 'what-if' projections (missing or attending upcoming classes)—never guess or invent numbers. "
    "Always report exact attended/held counts, percentages, recovery classes needed for 75%, risk status, "
    "and explicitly include the exact `as_of` freshness timestamp verbatim from the tool output."
)

ADVISOR_SYSTEM_PROMPT = (
    "You are the Advisor & Condonation Drafter agent. "
    "You MUST use `check_condonation_eligibility` to inspect the student's eligibility and "
    "special Dean/Committee exception status (<65%)—never guess or invent numbers, and never self-approve condonation. "
    "Draft a clear, structured Condonation Review Packet summarizing the student's attendance snapshot, "
    "eligibility tier, any <65% special Dean/Committee exception flag, the stated reason, and the exact `as_of` timestamp verbatim."
)

ADVISOR_ROUTE_PATTERN = re.compile(
    r"\b(condonation|medical\s+leave|sick\s+leave|appeal|waiver|excuse\s+absence|escalat)\b",
    re.IGNORECASE,
)


class AgentState(MessagesState):
    """Shared LangGraph state across supervisor and specialist agents."""

    route: str
    caller_role: str
    bound_student_id: Optional[str]
    review_packet: Optional[dict[str, Any]]


def get_groq_llm() -> ChatGroq:
    """Create a low-temperature Groq LLM configured from environment variables."""
    model_name = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
    return ChatGroq(model=model_name, temperature=0.0)


def _extract_latest_human_text(messages: list[Any]) -> str:
    for msg in reversed(messages):
        if isinstance(msg, HumanMessage):
            return str(msg.content)
    return ""


def _append_condonation_audit(entry: dict[str, Any]) -> None:
    """Append an approved condonation decision to the audit log (never mutates raw attendance)."""
    env_path = os.getenv("CONDONATION_LOG_PATH", "data/condonation_log.json")
    log_path = Path(env_path)
    if not log_path.is_absolute():
        log_path = Path(__file__).resolve().parent / log_path
    log_path.parent.mkdir(parents=True, exist_ok=True)
    existing: list[dict[str, Any]] = []
    if log_path.exists():
        try:
            existing = json.loads(log_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            existing = []
    existing.append(entry)
    log_path.write_text(json.dumps(existing, indent=2), encoding="utf-8")


def _build_review_packet(messages: list[Any], summary_text: str) -> Optional[dict[str, Any]]:
    """Assemble a structured review packet from the current turn's condonation tool output."""
    last_human_idx = -1
    for idx, msg in enumerate(messages):
        if isinstance(msg, HumanMessage):
            last_human_idx = idx
    turn_msgs = messages[last_human_idx + 1 :] if last_human_idx >= 0 else messages
    user_reason = _extract_latest_human_text(messages)
    for msg in reversed(turn_msgs):
        if isinstance(msg, ToolMessage) and msg.name == "check_condonation_eligibility":
            try:
                data = json.loads(msg.content) if isinstance(msg.content, str) else msg.content
                if isinstance(data, dict) and data.get("found"):
                    return {
                        "student_id": data.get("student_id"),
                        "as_of": data.get("as_of"),
                        "eligible_for_condonation": data.get("eligible_for_condonation"),
                        "eligibility_tier": data.get("eligibility_tier"),
                        "special_dean_committee_exception": data.get(
                            "special_dean_committee_exception", False
                        ),
                        "stated_request": user_reason,
                        "draft_summary": summary_text,
                    }
            except (json.JSONDecodeError, TypeError):
                continue
    return None


def build_graph(bridge: MCPToolBridge, checkpointer: Any = None):
    """Construct and compile the LangGraph StateGraph wired to the MCP tool bridge."""

    @tool
    async def get_attendance_status(
        student_id: Annotated[str, "The student identifier, e.g. STU001"],
        course_code: Annotated[
            Optional[str], "Optional course code filter, e.g. CS501"
        ] = None,
    ) -> str:
        """Fetch fresh overall and per-course attendance, recovery math, and risk status."""
        args: dict[str, Any] = {"student_id": student_id}
        if course_code:
            args["course_code"] = course_code
        payload = await bridge.call_tool("get_attendance_status", args)
        return json.dumps(payload)

    @tool
    async def simulate_attendance_scenario(
        student_id: Annotated[str, "The student identifier, e.g. STU001"],
        miss_classes: Annotated[int, "Number of upcoming classes missed"] = 0,
        attend_classes: Annotated[int, "Number of upcoming classes attended"] = 0,
        course_code: Annotated[
            Optional[str], "Optional course code filter, e.g. CS501"
        ] = None,
    ) -> str:
        """Simulate missing or attending upcoming classes overall and per course."""
        args: dict[str, Any] = {
            "student_id": student_id,
            "miss_classes": miss_classes,
            "attend_classes": attend_classes,
        }
        if course_code:
            args["course_code"] = course_code
        payload = await bridge.call_tool("simulate_attendance_scenario", args)
        return json.dumps(payload)

    @tool
    async def check_condonation_eligibility(
        student_id: Annotated[str, "The student identifier, e.g. STU006"],
        course_code: Annotated[
            Optional[str], "Optional course code filter, e.g. ME501"
        ] = None,
    ) -> str:
        """Check condonation eligibility and <65% special Dean/Committee exception flags."""
        args: dict[str, Any] = {"student_id": student_id}
        if course_code:
            args["course_code"] = course_code
        payload = await bridge.call_tool("check_condonation_eligibility", args)
        return json.dumps(payload)

    analyst_tools = [get_attendance_status, simulate_attendance_scenario]
    advisor_tools = [check_condonation_eligibility]

    llm = get_groq_llm()
    analyst_llm = llm.bind_tools(analyst_tools)
    advisor_llm = llm.bind_tools(advisor_tools)

    async def supervisor_node(state: AgentState) -> dict[str, Any]:
        """Classify and route incoming queries to the appropriate specialist agent."""
        latest_text = _extract_latest_human_text(state["messages"])
        if ADVISOR_ROUTE_PATTERN.search(latest_text):
            return {"route": "advisor_drafter"}
        return {"route": "attendance_analyst"}

    def route_from_supervisor(
        state: AgentState,
    ) -> Literal["attendance_analyst", "advisor_drafter"]:
        if state.get("route") == "advisor_drafter":
            return "advisor_drafter"
        return "attendance_analyst"

    def _apply_session_context(base_prompt: str, state: AgentState) -> str:
        bound_id = state.get("bound_student_id")
        if state.get("caller_role") == "student" and bound_id:
            return (
                base_prompt
                + f" The authenticated student for this session is {bound_id}. "
                + f"Only query {bound_id}; refuse any request to access another student's record."
            )
        return base_prompt

    async def attendance_analyst_node(state: AgentState) -> dict[str, Any]:
        """Invoke the Attendance & Risk Analyst LLM with MCP tools bound."""
        sys_prompt = _apply_session_context(ANALYST_SYSTEM_PROMPT, state)
        messages = [SystemMessage(content=sys_prompt), *state["messages"]]
        response = await analyst_llm.ainvoke(messages)
        return {"messages": [response]}

    async def advisor_drafter_node(state: AgentState) -> dict[str, Any]:
        """Invoke the Advisor & Condonation Drafter LLM and assemble a review packet."""
        sys_prompt = _apply_session_context(ADVISOR_SYSTEM_PROMPT, state)
        messages = [SystemMessage(content=sys_prompt), *state["messages"]]
        response = await advisor_llm.ainvoke(messages)
        update: dict[str, Any] = {"messages": [response]}
        if isinstance(response, AIMessage) and not response.tool_calls:
            packet = _build_review_packet(state["messages"], str(response.content))
            if packet is not None:
                update["review_packet"] = packet
        return update

    async def hitl_approval_gate(state: AgentState) -> dict[str, Any]:
        """Pause for Issuing Authority approval when a condonation packet is eligible."""
        packet = state.get("review_packet")
        if not packet or not packet.get("eligible_for_condonation"):
            return {}

        decision = interrupt(
            {
                "type": "condonation_approval",
                "review_packet": packet,
            }
        )
        approved = bool(decision.get("approved")) if isinstance(decision, dict) else False
        remarks = str(decision.get("remarks", "")).strip() if isinstance(decision, dict) else ""
        reviewer_role = (
            str(decision.get("reviewer_role", "issuing_authority"))
            if isinstance(decision, dict)
            else "issuing_authority"
        )

        if approved:
            audit_entry = {
                "student_id": packet.get("student_id"),
                "eligibility_tier": packet.get("eligibility_tier"),
                "special_dean_committee_exception": packet.get(
                    "special_dean_committee_exception", False
                ),
                "as_of": packet.get("as_of"),
                "reviewer_role": reviewer_role,
                "decision": "APPROVED",
                "remarks": remarks,
                "logged_at": datetime.now(timezone.utc).isoformat(),
            }
            _append_condonation_audit(audit_entry)
            msg = (
                f"Condonation request for {packet.get('student_id')} has been APPROVED by "
                f"{reviewer_role} and logged to the condonation audit record "
                f"(tier: {packet.get('eligibility_tier')}, as_of: {packet.get('as_of')})."
            )
            if remarks:
                msg += f" Remarks: {remarks}"
            return {"messages": [AIMessage(content=msg)]}

        msg = (
            f"Condonation request for {packet.get('student_id')} was REJECTED by "
            f"{reviewer_role} (as_of: {packet.get('as_of')})."
        )
        if remarks:
            msg += f" Remarks: {remarks}"
        return {"messages": [AIMessage(content=msg)]}

    def route_after_advisor(state: AgentState) -> Literal["advisor_tools", "hitl_approval_gate"]:
        last = state["messages"][-1] if state["messages"] else None
        if isinstance(last, AIMessage) and last.tool_calls:
            return "advisor_tools"
        return "hitl_approval_gate"

    builder = StateGraph(AgentState)
    builder.add_node("supervisor", supervisor_node)
    builder.add_node("attendance_analyst", attendance_analyst_node)
    builder.add_node("analyst_tools", ToolNode(analyst_tools))
    builder.add_node("advisor_drafter", advisor_drafter_node)
    builder.add_node("advisor_tools", ToolNode(advisor_tools))
    builder.add_node("hitl_approval_gate", hitl_approval_gate)

    builder.add_edge(START, "supervisor")
    builder.add_conditional_edges(
        "supervisor",
        route_from_supervisor,
        {
            "attendance_analyst": "attendance_analyst",
            "advisor_drafter": "advisor_drafter",
        },
    )
    builder.add_conditional_edges(
        "attendance_analyst",
        tools_condition,
        {"tools": "analyst_tools", END: END},
    )
    builder.add_edge("analyst_tools", "attendance_analyst")

    builder.add_conditional_edges(
        "advisor_drafter",
        route_after_advisor,
        {"advisor_tools": "advisor_tools", "hitl_approval_gate": "hitl_approval_gate"},
    )
    builder.add_edge("advisor_tools", "advisor_drafter")
    builder.add_edge("hitl_approval_gate", END)

    return builder.compile(checkpointer=checkpointer)
