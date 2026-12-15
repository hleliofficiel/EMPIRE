# Master expansion roadmap

This document tracks the transformation of AUTONOMOUS AI EMPIRE into a
tool-equipped, self-improving digital organization. It follows the
implementation-and-verification rules: one subsystem at a time, with tests.

## Current capability matrix

| Capability | Provider | State |
|---|---|---|
| Agent orchestration | tasks.py + orchestrator.py | DEPLOYED |
| Agent memory (key-value) | memory.py | DEPLOYED |
| Layered memory (episodic/semantic/procedural) | memory_cortex.py | DEPLOYED |
| Vector embeddings (offline hashing) | embeddings.py | DEPLOYED |
| Knowledge graph | knowledge_graph.py | DEPLOYED |
| Tool registry + plugins | tool_registry.py | DEPLOYED |
| Execution tracing | tracing.py | DEPLOYED |
| Human approval inbox | approvals.py | DEPLOYED |
| Dynamic specialist agents | agent_factory.py | DEPLOYED |
| Self-reflection loop | reflection.py | DEPLOYED |
| Private browser per agent | browser.py | DEPLOYED |
| Owner Q&A (Telegram + API) | owner_qa.py | DEPLOYED |
| Self-development review | self_development.py | DEPLOYED |
| Open-source discovery | opensource_discovery.py | DEPLOYED |
| Capability matrix | tech_inventory.py | DEPLOYED |
| Task verification (evidence) | verification.py | DEPLOYED |
| Sandbox code execution | sandbox.py | DEPLOYED |
| Multi-language (8) | i18n.py | DEPLOYED |
| Finance / money rules | finance.py | DEPLOYED |
| Payments (Stripe/PayPal) | payments.py | DEPLOYED |
| Telegram control | telegram_bot.py + commands.py | DEPLOYED |
| AI provider routing | ai_providers.py | DEPLOYED |

## Subsystems still to build (prioritized)

1. **Software factory agents** (architecture, backend, frontend, QA, DevOps, code review, docs). Reuse OpenHands/Aider/Cline via adapters in the sandbox. State: DEPLOYED (software_factory.py + code_agent.py, sandbox evidence).
2. **Model intelligence department** (model registry, benchmarking, routing by task, cost tracking). State: DEPLOYED (model_intelligence.py).
3. **MCP gateway** (discover, validate, register, scope tools). State: DEPLOYED (mcp_gateway.py).
4. **Workflow automation** (Activepieces/Temporal/Kestra evaluation). State: DEPLOYED (workflows.py + temporal_client.py).
5. **Observability platform** (OpenTelemetry, Langfuse/Phoenix, Prometheus/Grafana). State: DEPLOYED (observability.py + otel_exporter.py + langfuse_client.py).
6. **Security and sandboxing** (rootless containers, gVisor/Firecracker evaluation, secret rotation). State: DISCOVERED.
7. **Advanced memory backends** (Qdrant wiring, pgvector, Letta/Mem0 evaluation). State: DISCOVERED.
8. **Browser/computer-use agents** (Browser Use, Skyvern evaluation). State: DISCOVERED.
9. **Digital business operations** (CRM, subscriptions, invoicing automation, conversion tracking). State: PARTIAL.
10. **Infrastructure management** (monitoring, auto-restart, backup testing, capacity forecasting). State: PARTIAL.
11. **Telegram full control** (tool inventory, open-source discoveries, deployments, perf evals). State: DEPLOYED. Commands: /tools, /discoveries, /capabilities, /perf, /sandbox, /skills.
12. **Self-engineering cycle** (OBSERVE→...→LEARN with rollback). State: PARTIAL (self_development + reflection exist; full cycle pending).

## Integration rules

- Evaluate license, security, dependencies, and resource cost before integrating.
- Prefer adapters and modular services over replacing working components.
- Maintain a known-good version and rollback procedure.
- Verify with real tests before claiming a capability is DEPLOYED.
- Never remove security controls, owner permissions, audit records, spend limits, or approval requirements during self-improvement.

## State definitions

DISCOVERED, UNDER_REVIEW, APPROVED, INTEGRATING, TESTING, VERIFIED, DEPLOYED, DEPRECATED, REJECTED.
