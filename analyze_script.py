import re

for filename in ['7911e8a072863cdf.js', '82833103ff1460c9.js']:
    print(f"=== {filename} ===")
    with open(filename, 'r', encoding='utf-8') as f:
        text = f.read()
    
    # search fetch
    matches = re.findall(r'fetch\([^)]+\)', text)
    for m in matches:
        print("  FETCH:", m[:120])

    # search urls or paths
    paths = set(re.findall(r'["\'](/[a-zA-Z0-9_/?&=.-]+)["\']', text))
    for p in sorted(paths):
        if any(x in p for x in ['api', 'source', 'stream', 'embed', 'player', 'data']):
            print("  PATH:", p)

    # search urls
    urls = set(re.findall(r'["\'](https?://[a-zA-Z0-9_/?&=.-]+)["\']', text))
    for u in sorted(urls):
        if not any(x in u for x in ['react', 'w3.org', 'schema.org']):
            print("  URL:", u)
