"""Generate a small, realistic research-paper PDF used by the tests and demo.

Run directly to write `sample_paper.pdf`:  python tests/make_sample_pdf.py out.pdf
"""

from __future__ import annotations

import sys
import textwrap

import pymupdf as fitz

TITLE = "Sparse Mixture Retrieval for Grounded Question Answering"
AUTHORS = "Ada Lovelace, Alan Turing, Grace Hopper   (arXiv:2403.01234v2 [cs.CL])"
SECTIONS = [
    ("Abstract", "We introduce Sparse Mixture Retrieval (SMR), a retrieval method that routes each query to a small set of expert indexes before reranking passages with a cross-encoder. On three open-domain question answering benchmarks SMR improves exact match by 4.1 points over dense retrieval while reducing index memory by 38 percent. We further show that grounding answers in retrieved passages reduces hallucinated citations."),
    ("1 Introduction", "Large language models answer questions fluently but often fabricate sources [1]. Retrieval-augmented generation grounds answers in documents [2, 3]. Dense retrievers such as DPR (Karpukhin et al., 2020) encode questions and passages into a shared vector space, yet a single index struggles with heterogeneous corpora. Mixture-of-experts layers [4] suggest an alternative: route inputs to specialised components. Our contribution is threefold: a routing network over expert indexes, a cross-encoder reranker, and a citation-faithfulness evaluation."),
    ("2 Related Work", "Sparse retrieval with BM25 [5] remains a strong baseline. The Transformer architecture [6] underlies both our encoders and the reranker. Retrieval-augmented generation was introduced by Lewis et al. (2020) and extended to long contexts [3]. Unlike prior work, SMR learns which index to query."),
    ("3 Method", "SMR has three stages. First, a router computes a softmax over K expert indexes from the question embedding and selects the top two experts. Second, each selected expert returns its top 50 passages using maximum inner product search. Third, a cross-encoder scores every question-passage pair and the top five passages are given to the reader. The router is trained with a load-balancing loss so that experts receive similar traffic. We use K = 8 experts, each built from a topical cluster of the corpus."),
    ("4 Experiments", "We evaluate on Natural Questions, TriviaQA and WebQuestions. Baselines are BM25, DPR and a single dense index with the same reranker. Table 1 reports exact match. SMR reaches 48.7 on Natural Questions versus 44.6 for DPR, 69.2 on TriviaQA versus 66.1, and 46.3 on WebQuestions versus 42.0. Index memory drops from 61 GB to 38 GB because each expert stores compressed vectors."),
    ("5 Limitations", "Routing errors propagate: when the router selects the wrong experts the reranker cannot recover the answer. SMR also needs a clustering step whenever the corpus changes."),
    ("6 Conclusion", "Sparse Mixture Retrieval routes questions to expert indexes and reranks results, improving accuracy and memory use. Future work will learn the clustering jointly with the router."),
]
REFERENCES = [
    "[1] Ji, Z., Lee, N., Frieske, R. Survey of hallucination in natural language generation. ACM Computing Surveys, 2023.",
    "[2] Lewis, P., Perez, E., Piktus, A. Retrieval-augmented generation for knowledge-intensive NLP tasks. In NeurIPS, 2020. arXiv:2005.11401",
    "[3] Borgeaud, S., Mensch, A. Improving language models by retrieving from trillions of tokens. In ICML, 2022.",
    "[4] Shazeer, N., Mirhoseini, A. Outrageously large neural networks: The sparsely-gated mixture-of-experts layer. In ICLR, 2017.",
    "[5] Robertson, S., Zaragoza, H. The probabilistic relevance framework: BM25 and beyond. Foundations and Trends in Information Retrieval, 2009. doi:10.1561/1500000019",
    "[6] Vaswani, A., Shazeer, N., Parmar, N. Attention is all you need. In NeurIPS, 2017.",
    "[7] Karpukhin, V., Oguz, B., Min, S. Dense passage retrieval for open-domain question answering. In EMNLP, 2020.",
]


def build(path: str) -> str:
    doc = fitz.open()
    page = doc.new_page()
    y = 72

    def ensure(space: float):
        nonlocal page, y
        if y + space > 760:
            page = doc.new_page()
            y = 72

    def write(text: str, size: float, font: str = "helv", width: int = 95):
        nonlocal y
        for line in textwrap.wrap(text, width=width) or [""]:
            ensure(size * 1.5)
            page.insert_text((72, y), line, fontsize=size, fontname=font)
            y += size * 1.45

    write(TITLE, 17, "hebo", width=55)
    y += 6
    write(AUTHORS, 10)
    y += 14
    for heading, body in SECTIONS:
        ensure(60)
        write(heading, 12, "hebo")
        y += 3
        write(body, 10)
        y += 12
    ensure(60)
    write("References", 12, "hebo")
    y += 3
    for ref in REFERENCES:
        write(ref, 9, width=105)
        y += 2
    doc.set_metadata({"title": "", "author": ""})
    doc.save(path)
    doc.close()
    return path


if __name__ == "__main__":
    build(sys.argv[1] if len(sys.argv) > 1 else "sample_paper.pdf")
