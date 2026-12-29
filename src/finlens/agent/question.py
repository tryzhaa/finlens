"""A question goes through: screen, route, then SQL or page search, or a refusal. Each one is audited.

A LangGraph graph with a step limit. The model picks between two read-only tools; it cannot act on anything."""
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from finlens.ask import sql_route, text_route
from finlens.ask.answer import Answer, Context, route, screen
from finlens.store.ledger import audit

STEP_LIMIT = 8


class State(TypedDict, total=False):
    question: str
    filters: object
    route: str
    answer: Answer


def run(question: str, context: Context) -> Answer:
    def check(state: State) -> State:
        masked, filters, refused = screen(state["question"], context)
        return {"question": masked, "filters": filters, "route": "refused" if refused else ""}

    def choose(state: State) -> State:
        return {"route": route(state["question"], context)}

    def query(state: State) -> State:
        return {"answer": sql_route.answer(state["question"], context)}

    def search(state: State) -> State:
        return {"answer": text_route.answer(state["question"], state["filters"], context)}

    def refuse(state: State) -> State:
        return {"answer": Answer(None, [], "none")}

    def record(state: State) -> State:
        answer = state["answer"]
        audit(context.admin, "question", None, {
            "question": state["question"], "route": state["route"], "query": answer.query,
            "answer": answer.value, "sources": [[s.file, s.page] for s in answer.sources],
            "model": context.llm.model}, actor=context.user)
        return {}

    graph = StateGraph(State)
    for step, node in (("screen", check), ("choose", choose), ("sql", query), ("search", search),
                       ("refuse", refuse), ("record", record)):
        graph.add_node(step, node)
    graph.add_edge(START, "screen")
    graph.add_conditional_edges("screen", lambda s: "refuse" if s["route"] == "refused" else "choose")
    graph.add_conditional_edges("choose", lambda s: "search" if s["route"] == "text" else "sql")
    for step in ("sql", "search", "refuse"):
        graph.add_edge(step, "record")
    graph.add_edge("record", END)
    return graph.compile().invoke({"question": question}, {"recursion_limit": STEP_LIMIT})["answer"]
