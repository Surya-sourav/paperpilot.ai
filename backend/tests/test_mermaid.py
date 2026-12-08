"""Mermaid clean-up for diagrams written by real models (gpt-oss on Groq, etc.)."""

from paperpilot.agents.visual import sanitize_mermaid


def test_quoted_strings_used_as_node_ids_get_ids():
    code = 'flowchart TD\n    "Question" --> "Router (softmax over 8 experts)"\n    "Router (softmax over 8 experts)" --> "Top-2"'
    out = sanitize_mermaid(code)
    assert out.splitlines()[1].strip() == 'q1["Question"] --> q2["Router (softmax over 8 experts)"]'
    assert out.splitlines()[2].strip() == 'q2["Router (softmax over 8 experts)"] --> q3["Top-2"]'


def test_valid_diagrams_are_untouched():
    code = '```mermaid\nflowchart LR\n  A["Query"] -->|"routes to"| B["Experts"]\n  B -- "top 2" --> C{"Rerank?"}\n  C --> D>"Answer"]\n  subgraph "Index"\n  E[(DB)]\n  end\n```'
    out = sanitize_mermaid(code)
    assert out == code.removeprefix("```mermaid\n").removesuffix("\n```")


def test_unquoted_labels_with_parentheses_get_quoted():
    out = sanitize_mermaid("graph TD\n  A[Router (top-2)] --> B[Reader]")
    assert out.splitlines()[1].strip() == 'A["Router (top-2)"] --> B[Reader]'


def test_mixed_and_ampersand():
    out = sanitize_mermaid('flowchart TD\n  A["Start"] --> "Middle" & "Other"')
    assert out.splitlines()[1].strip() == 'A["Start"] --> q1["Middle"] & q2["Other"]'


def test_non_flowcharts_pass_through_and_garbage_is_rejected():
    seq = "sequenceDiagram\n  Alice->>Bob: \"hi\""
    assert sanitize_mermaid(seq) == seq
    assert sanitize_mermaid("not a diagram") is None


def test_literal_newlines_in_labels_become_line_breaks():
    out = sanitize_mermaid('flowchart TD\n  R["Router\\nTop-2"] --> E["Experts"]')
    assert out.splitlines()[1].strip() == 'R["Router<br/>Top-2"] --> E["Experts"]'
