
import argparse
import json
import uuid
import time

from dotenv import load_dotenv
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from monitoring.tracer import MonitoringTracer
from registration import run_registration_test


load_dotenv()

conversation_id = str(uuid.uuid4())
app = None

# Keep conversation history
messages = []


def run_turn(user_input):

    global app, messages

    if app is None:
        from agent import get_agent

        app = get_agent()

    turn_id = str(uuid.uuid4())
    previous_message_count = len(messages)

    tracer = MonitoringTracer(
        conversation_id=conversation_id,
        turn_id=turn_id
    )

    start_time = time.perf_counter()
    status = "error"

    print("\n========== NEW TURN ==========")
    print("Conversation:", conversation_id)
    print("Turn:", turn_id)

    tracer.log_event(
        "turn_started",
        {
            "user_input": user_input
        }
    )

    try:
        result = app.invoke(
            {
                "messages": messages + [
                    HumanMessage(content=user_input)
                ]
            },
            config={
                "configurable": {
                    "thread_id": conversation_id
                },
                "run_name": "document_agent_turn",
                "tags": ["monitoring-test"],
                "metadata": {
                    "conversation_id": conversation_id,
                    "turn_id": turn_id
                },
                "callbacks": [tracer]
            }
        )

        messages = result["messages"]

        for message in messages[previous_message_count:]:
            if isinstance(message, HumanMessage):
                continue

            message_metadata = {
                "role": "assistant" if isinstance(message, AIMessage) else "tool",
                "content": message.content
            }

            if isinstance(message, AIMessage) and message.tool_calls:
                message_metadata["tool_calls"] = [
                    {
                        "id": tool_call.get("id"),
                        "name": tool_call.get("name"),
                        "args": tool_call.get("args")
                    }
                    for tool_call in message.tool_calls
                ]
            elif isinstance(message, ToolMessage):
                message_metadata["tool_name"] = message.name
                message_metadata["tool_call_id"] = message.tool_call_id

            tracer.log_event("chat_message", message_metadata)

        last_message = messages[-1]

        print("\nAI:", last_message.text)
        status = "success"

    except Exception as exc:

        tracer.log_event(
            "turn_error",
            {
                "error_type": type(exc).__name__
            }
        )

        print("Agent error:", type(exc).__name__)

    finally:

        total_latency = (
            time.perf_counter() - start_time
        ) * 1000

        tracer.log_event(
            "turn_completed",
            {
                "status": status,
                "llm_calls": tracer.llm_calls,
                "tool_calls": tracer.tool_calls,
                "token_usage": tracer.get_token_usage(),
                "total_latency_ms": round(
                    total_latency, 2
                )
            }
        )

        tracer.save_logs()

        print("\n========== MONITORING ==========")
        print("Status:", status)
        print("LLM Calls:", tracer.llm_calls)
        print("Tool Calls:", tracer.tool_calls)
        token_usage = tracer.get_token_usage()
        print(
            "Input Tokens:",
            token_usage["input_tokens"]
            if token_usage["input_tokens"] is not None
            else "N/A"
        )
        print(
            "Output Tokens:",
            token_usage["output_tokens"]
            if token_usage["output_tokens"] is not None
            else "N/A"
        )
        print(
            "Total Tokens:",
            token_usage["total_tokens"]
            if token_usage["total_tokens"] is not None
            else "N/A"
        )
        print("Latency:", round(total_latency, 2), "ms")
        print("================================")


if __name__ == "__main__":

    parser = argparse.ArgumentParser(
        description="Run a local simulated registration test or chat with the agent."
    )
    parser.add_argument(
        "--run-test",
        metavar="CASE_ID",
        help="Run the registration workflow directly, e.g. CASE_001",
    )
    args = parser.parse_args()

    if args.run_test:
        result = run_registration_test(args.run_test)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        raise SystemExit(0)

    print("===== REGISTRATION TEST AGENT =====")

    while True:

        user_input = input("\nYou: ").strip()

        if user_input.lower() in ["exit", "quit"]:
            break

        if not user_input:
            continue

        run_turn(user_input)

    print("\nConversation finished.")
