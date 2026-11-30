"""Convert the mysql --batch export (TSV) to CSV.
mysql escapes \\n and \\t inside values but not \\r, so read with
lineterminator='\\n' and replace stray carriage returns."""
import sys
import pandas as pd

src, out = sys.argv[1], sys.argv[2]
df = pd.read_csv(src, sep="\t", dtype=str, keep_default_na=False,
                 quoting=3, lineterminator="\n")
df.columns = df.columns.str.strip()
df = df.replace("\r", " ", regex=True).apply(lambda s: s.str.strip())
df.to_csv(out, index=False)
print(f"{len(df)} rows, {df.shape[1]} columns, "
      f"{df['in_date'].min()} -> {df['in_date'].max()}")