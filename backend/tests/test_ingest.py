from paperpilot.ingest.references import make_reference, resolve_citations
from paperpilot.retrieval import PaperIndex


def test_parses_structure(paper):
    assert paper.title == "Sparse Mixture Retrieval for Grounded Question Answering"
    assert paper.arxiv_id == "2403.01234"
    assert paper.abstract and paper.abstract.startswith("We introduce Sparse Mixture Retrieval")
    assert {"1 Introduction", "3 Method", "4 Experiments", "References"} <= set(paper.outline())
    assert all(c.page >= 1 for c in paper.chunks)
    assert not any(c.section == "References" for c in paper.chunks)


def test_bibliography(paper):
    refs = {r.index: r for r in paper.references}
    assert len(refs) == 7
    assert refs[2].title == "Retrieval-augmented generation for knowledge-intensive NLP tasks"
    assert refs[2].year == 2020 and refs[2].arxiv_id == "2005.11401"
    assert refs[5].doi == "10.1561/1500000019"
    assert refs[6].title == "Attention is all you need" and refs[6].first_author == "Vaswani"


def test_reference_styles():
    r = make_reference(1, "Kingma, D. P. and Ba, J. (2015). Adam: A method for stochastic optimization. In ICLR.")
    assert r.title == "Adam: A method for stochastic optimization" and r.year == 2015
    r = make_reference(1, "A. Vaswani, N. Shazeer, and N. Parmar. Attention is all you need. In NeurIPS, 2017.")
    assert r.title == "Attention is all you need" and r.first_author == "Vaswani"


def test_resolves_in_text_citations(paper):
    found = resolve_citations("grounds answers [2, 3]; DPR (Karpukhin et al., 2020) and [4-6]", paper.references)
    assert [r.index for r in found] == [2, 3, 4, 5, 6, 7]


def test_retrieval_finds_results_chunk(paper):
    hits = PaperIndex(paper).search("exact match on Natural Questions versus DPR", k=3)
    assert hits and "48.7" in " ".join(c.text for c, _ in hits)
