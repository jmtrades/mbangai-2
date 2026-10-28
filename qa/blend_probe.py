import sys
from operator_ai import retrieval, layers
q = sys.argv[1]
res = retrieval.recall(q, [q], pool=24)
out, info = layers.blend(q, res)
print(info)
for r in out:
    c = r["chunk"]
    print(layers.layer_of(c), c.corpus, c.title[:60], "|", c.text[:160].replace("\n", " "))
