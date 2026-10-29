"""Built-in demo paper (text written for this tool, not a real publication).

Lets the audit flow run without an API key. Claim 5 cites a quote that
does not exist in the text, to show what a fabricated note looks like.
"""

from paper_audit.extract import ExtractedClaim, Extraction
from paper_audit.pdf import ParsedParagraph

SAMPLE_FILENAME = "sample-paper.pdf"

SAMPLE_PARAGRAPHS = [
    ParsedParagraph(1, "Sample: A Stacked-Bar Technique for Multi-Attribute Rankings"),
    ParsedParagraph(1, "Abstract. Rankings are everywhere, yet a single rank hides how the underlying attributes combine. We present a stacked-bar technique that lets people build, inspect, and compare rankings over attributes with different scales. A small qualitative study suggests the approach is practical."),
    ParsedParagraph(1, "1 Introduction. Drawing a ranked list is simple. Interpreting it is not, because a single rank hides how the underlying attributes combine to produce the order. Comparing two rankings, for example across years or across scoring methods, is harder still without dedicated exploration tools."),
    ParsedParagraph(3, "3 Method. In our design, each bar is split into segments, one per attribute, sized by its weight. Users can combine attributes by weighted sum or by taking the maximum, and can filter or remap values interactively. To compare several rankings side by side we connect them with slope lines."),
    ParsedParagraph(5, "4 Evaluation. We ran a qualitative study with 8 participants. Each worked with two real datasets: a university ranking and a nutrition table. Sessions were observed and followed by a short interview."),
    ParsedParagraph(6, "5 Results. Overall, all participants completed the ranking tasks within minutes and described the tool as intuitive. Several said it felt more direct than their usual spreadsheet workflow. We did not measure task time with a stopwatch."),
    ParsedParagraph(7, "6 Discussion. Slope lines become cluttered when rank differences are large, since many steep lines cross. Our current prototype also requires manual adjustment of weights; automatic suggestions are left for future work."),
]

SAMPLE_EXTRACTION = Extraction(
    title="Sample: A Stacked-Bar Technique for Multi-Attribute Rankings",
    authors="Demo Author",
    year="2026",
    claims=[
        ExtractedClaim(column="Problem", kind="extract", text="A ranking is easy to draw but hard to interpret, because one rank hides how many attributes produced it.", quote="a single rank hides how the underlying attributes combine", rationale=None),
        ExtractedClaim(column="Method", kind="extract", text="The technique uses stacked bars with one segment per weighted attribute, and slope graphs to compare rankings.", quote="each bar is split into segments, one per attribute, sized by its weight", rationale=None),
        ExtractedClaim(column="Method", kind="extract", text="It was evaluated in a qualitative study with 8 participants.", quote="qualitative study with 8 participants", rationale=None),
        ExtractedClaim(column="Finding", kind="extract", text="Participants finished the ranking tasks quickly and called the tool intuitive.", quote="all participants completed the ranking tasks within minutes and described the tool as intuitive", rationale=None),
        ExtractedClaim(column="Finding", kind="extract", text="Users were 40% faster than with spreadsheets.", quote="reduced task time by 40% compared to spreadsheets", rationale=None),
        ExtractedClaim(column="Limitations", kind="extract", text="Slope graphs get cluttered when rank differences are large.", quote="Slope lines become cluttered when rank differences are large", rationale=None),
        ExtractedClaim(column="Limitations", kind="inference", text="No control condition or baseline tool was tested, so the claim of being better than spreadsheets is only anecdotal.", quote=None, rationale="Not stated by the authors. Derived from the Evaluation section, which describes only one condition."),
        ExtractedClaim(
            column="So what",
            kind="draft",
            text="This paper builds stacked-bar ranking exploration but does not evaluate against a spreadsheet baseline with timed tasks — my project does ______. Gap to fill: ______.",
            quote=None,
            rationale=None,
        ),
    ],
)
