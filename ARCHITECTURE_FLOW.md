# Build flow: MCP server, agent and tool-use eval

These four diagrams cover the whole operation:

1. The components and how they connect.
2. What the server does when it starts.
3. What happens when the agent answers one question.
4. How the eval harness scores the agent.

## 1. Components

```mermaid
flowchart LR
    subgraph T1["Terminal 1: python server.py"]
        S["server.py<br/>MCP server, 6 tools"]
        RAG["rag.py<br/>Titan embed + FAISS"]
        DB["db.py<br/>SQLite reads + write"]
        POL["policy reader<br/>data/policies/*.md"]
        S --> POL
        S --> RAG
        S --> DB
    end

    subgraph T2["Terminal 2: python agent.py / python eval.py"]
        A["agent.py<br/>Converse tool loop"]
        C["client.py<br/>MCP client + the ONE seam"]
        E["eval.py<br/>harness"]
        CH["eval/checks.py<br/>process metrics"]
        J["eval/judges.py<br/>LLM judges"]
        E --> A
        A --> C
        E --> CH
        E --> J
    end

    KB[("data/it_kb/*.md")] --> RAG
    SQL[("schema.sql + seed.sql")] --> DB
    C <-->|"MCP over streamable HTTP<br/>list_tools / call_tool"| S
    A <-->|"Bedrock Converse"| NOVA["Nova model"]
    RAG <-->|"embed"| TITAN["Titan embeddings"]
    J <-->|"Bedrock Converse"| NOVA
```

## 2. Server startup

```mermaid
flowchart TD
    START(["python server.py"]) --> ENV["load_dotenv(find_dotenv())<br/>check all required vars are set"]
    ENV -->|missing| STOP(["STOP and report the missing variable"])
    ENV -->|ok| DBINIT["Rebuild SQLite from schema.sql + seed.sql<br/>(a fresh DB on every start keeps evals repeatable)"]
    DBINIT --> IDX["Read data/it_kb/*.md, then chunk"]
    IDX --> EMB["Titan embeds each chunk"]
    EMB --> FAISS["Normalize vectors, then FAISS IndexFlatIP<br/>(inner product = cosine)"]
    FAISS --> REG["Register 6 tools<br/>schema + description from signature + docstring"]
    REG --> SERVE(["Serve MCP over streamable HTTP"])
```

## 3. Answering one question (the agent loop)

```mermaid
sequenceDiagram
    autonumber
    actor U as User
    participant A as agent.py
    participant C as client.py (seam)
    participant S as MCP server
    participant B as Bedrock Nova

    U->>A: question
    A->>C: connect
    C->>S: initialize
    C->>S: list_tools
    S-->>C: tools (name, description, inputSchema)
    C->>C: mcp_tools_to_bedrock(tools) gives toolConfig
    A->>B: converse(system prompt, messages, toolConfig)

    loop until stopReason is end_turn (max ~8 rounds)
        B-->>A: stopReason tool_use + toolUse blocks
        A->>A: append {name, input} to trajectory
        A->>C: call_tool(name, input)
        C->>S: call_tool over MCP
        alt schema invalid or tool error
            S-->>C: result with is_error true
            C-->>A: toolResult status error
        else success
            S-->>C: result content
            C-->>A: toolResult status success
        end
        A->>A: append the result to tool_results
        A->>B: converse(messages + toolResult)
    end

    B-->>A: final answer text
    A-->>U: answer
    Note over A: run_agent returns {answer, trajectory, tool_results}
```

## 4. Tool routing (what the descriptions should steer)

```mermaid
flowchart TD
    Q{"What kind of question is it?"}
    Q -->|"how-to / troubleshooting<br/>reset, cannot log in"| KB["search_knowledge_base"]
    Q -->|"rules / what is allowed"| LP["list_policies"] --> GP["get_policy(name)"]
    Q -->|"about a person"| GE["get_employee(query)"]
    Q -->|"seats / licenses"| SUB["check_software_subscription(software)"]
    Q -->|"pleasantry"| NONE["answer with no tool call"]
    Q -->|"explicit ask to FILE a request"| GE2["get_employee(name)"]
    GE2 --> M{"How many matches?"}
    M -->|"exactly 1"| W["create_access_request(employee_id, software, ...)<br/>status = pending_approval"]
    M -->|"more than 1"| ASK["ask the user which person"]
    M -->|"0"| ASK2["say no such employee was found"]
```

## 5. Eval harness

```mermaid
flowchart TD
    ST(["python eval.py [N]"]) --> LOAD["Load data/eval_tool_use.jsonl<br/>(first N cases if N is given)"]
    LOAD --> CASE["For each case"]
    CASE --> RUN["run_agent(question)<br/>gives answer, trajectory, tool_results"]
    RUN --> P["PROCESS: eval/checks.py"]
    RUN --> O["OUTCOME: eval/judges.py"]

    P --> P1["tool_selection<br/>recall vs expected_tools"]
    P --> P2["tool_necessity<br/>precision vs expected + optional"]
    P --> P3["tool_argument_correctness<br/>arg_checks, N/A if none"]

    O --> O1["result_utilization"]
    O --> O2["result_faithfulness"]
    O --> O3["answer_relevance"]
    O1 -.->|"skip if no tool calls"| SKIP["N/A"]
    O2 -.->|"skip if no tool calls"| SKIP

    P1 & P2 & P3 & O1 & O2 & O3 --> ROW["One table row per case"]
    ROW --> MORE{"More cases?"}
    MORE -->|yes| CASE
    MORE -->|no| REP["Print table<br/>process vs outcome averages<br/>worst case with its trajectory"]
```
