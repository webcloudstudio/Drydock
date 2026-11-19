from drydock.plan_batch_context import batch_parts
from drydock.plan_graph import PlannedStory
from drydock.prompt_assembly import PromptAssembly, part


def test_stage_two_selects_only_explicitly_separable_features():
    paths = ["sources/" + x + ".md" for x in ("elephant", "deer", "shared", "unknown")]
    analysis = "### Story Realization Map\n| E | Elephant | `sources/elephant.md`, `sources/shared.md` |\n| D | Deer | `sources/deer.md`, `sources/shared.md` |\n## Source Roles\n"
    analysis += "\n".join(f"| {path} | specification | context | prompt-only |" for path in paths)
    assembly = PromptAssembly((
        part("ANALYSIS.md", analysis),
        *(part(p, p, role="source file") for p in paths),
    ))
    stories = tuple(PlannedStory(x, implements=x + ".md") for x in "EDU")
    e_prefix, e = batch_parts(assembly, stories, {"E.md"})
    d_prefix, d = batch_parts(assembly, stories, {"D.md"})
    assert e_prefix == d_prefix
    assert [p.label for p in e] == [paths[0], *paths[2:]]
    assert [p.label for p in d] == paths[1:]
    assert [p.label for p in batch_parts(assembly, stories, {"U.md"})[1]] == paths


def test_staged_mixed_spec_keeps_global_algorithm_and_current_examples():
    from drydock.plan_batch_context import _corpus

    body = "# Global\nalgorithm\n## Deer\ndeer prose\n```` example\ndeer example\n````\n## Elephant\nelephant prose\n```` example\nelephant example\n````\n"
    corpus = part("sources/spec.txt", body)
    output = _corpus(corpus, "elephant", {"deer": {"D"}, "elephant": {"E"}}, {"E"}).text
    assert "algorithm" in output and "elephant example" in output
    assert "deer example" not in output and "## Deer" in output
    assert _corpus(corpus, "", {}, {"E"}) == corpus


def test_runner_and_explicit_asset_selectors_enable_corpus_excerpts_only_for_this_batch():
    import json

    asset = "sources/examples.txt"
    analysis = f"## Source Roles\n| {asset} | normative corpus | context | stage |\n| sources/check.py | runner | context | stage |\n"
    gates = {
        "stories": [
            {"id": key, "gate": ["sources/check.py", asset, "--pattern", f"^{title}$"]}
            for key, title in (("E", "Elephant"), ("D", "Deer"))
        ]
    }
    examples = (
        "## Deer\n```` example\ndeer case\n````\n## Elephant\n```` example\nelephant case\n````\n"
    )
    data = PromptAssembly((
        part("ANALYSIS.md", analysis),
        part("STORY_GUIDANCE.json", json.dumps(gates)),
        part(asset, examples, role="source file"),
        part("sources/check.py", "runner contract", role="source file"),
    ))
    stories = (PlannedStory("E", implements="FEATURE-E.md"),)
    shared, selected = batch_parts(data, stories, {"FEATURE-E.md"})
    text = PromptAssembly(tuple(shared + selected)).rendered_text
    assert asset in text and "^Elephant$" in text and "runner contract" in text
    assert "elephant case" in text and "deer case" not in text
    assert "deer case" in data.rendered_text
