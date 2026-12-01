# books/

One YAML file per PDF, named after the PDF (`<pdf-name>.yaml`, the PDF's file name without the `.pdf`
extension): which layout family reads it, which columns hold
which year and figure, and its status. Do not write these by hand. Drop the PDF in `../inbox/` and run:

```bash
python scripts/budget.py read   --gov <id> <pdf>
python scripts/budget.py detect --gov <id> <pdf>    # writes the draft books/<stem>.yaml here
```

Then review the draft (`budget.py review`). To mark it reviewed, change `status: draft` to `status: reviewed` **and delete its `_generated:` line**: `parse` refuses a book that still carries the draft note. Then run `budget.py parse`. Leave this folder holding only this file until
`detect` writes the first draft.
