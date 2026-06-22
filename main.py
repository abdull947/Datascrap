#!/usr/bin/env python3
"""
main.py
========
Terminal entry point for the NetSol Tech chatbot.
Run after build_vectorstore.py has been run at least once.

Usage:
    python3 main.py
"""

from chatbot_graph import ask, build_graph


def main():
    print("NetSol Tech Chatbot (type 'exit' to quit)\n")
    print("Loading vector store and model...")
    graph = build_graph()
    print("Ready! Ask me anything about NetSol Tech.\n")

    history = []  # list of {"role": "user"/"assistant", "content": str}
    MAX_HISTORY_TURNS = 10  # keep last N messages to limit prompt size

    while True:
        question = input("You: ").strip()
        if question.lower() in ("exit", "quit"):
            print("Bye!")
            break
        if not question:
            continue

        answer, docs = ask(graph, question, history)
        print(f"\nBot: {answer}\n")

        history.append({"role": "user", "content": question})
        history.append({"role": "assistant", "content": answer})
        history = history[-MAX_HISTORY_TURNS:]

        sources = sorted({
            d.metadata.get("source_url", "")
            for d in docs
            if d.metadata.get("source_url")
        })
        if sources:
            print("Sources:")
            for s in sources:
                print(f"  - {s}")
        print()


if __name__ == "__main__":
    main()