from io import BytesIO

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

PAGES = (
    (
        "Study notes   /   Search.",
        "Retrieval finds passages relevant to a question.",
        "Embeddings represent text as vectors so similar ideas can be compared.",
        "A vector database stores the vectors alongside the original passages.",
    ),
    (
        "Study notes   /   Evidence.",
        "Grounding means using retrieved evidence to support the answer.",
        "Page citations let readers check a claim against the original document.",
        "If evidence is missing, the assistant should say so.",
    ),
)


def sample_pdf(pages: tuple[tuple[str, ...], ...] = PAGES) -> bytes:
    writer = PdfWriter()
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    for lines in pages:
        page = writer.add_blank_page(width=612, height=792)
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
        )
        lines = tuple(
            line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") for line in lines
        )
        stream = DecodedStreamObject()
        commands = [f"BT /F1 20 Tf 50 715 Td ({lines[0]}) Tj /F1 12 Tf"]
        commands.extend(f"0 -34 Td ({line}) Tj" for line in lines[1:])
        stream.set_data(("\n".join(commands) + "\nET").encode("ascii"))
        page[NameObject("/Contents")] = writer._add_object(stream)
    output = BytesIO()
    writer.write(output)
    return output.getvalue()
