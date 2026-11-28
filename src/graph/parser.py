import re
from pathlib import Path
from collections import defaultdict
from dataclasses import dataclass, field

AGENT_FOLDERS = {
    "tom": [
        "02-GEG/TOM",
        "02-GEG/JAY",
        "08-CROSS-REFERENCE",
        "04-CROSS-REFERENCE",
        "01-AGENTS-SHARED/CARL",
        "00-MASTER",
    ],
    "jay": [
        "02-GEG/JAY",
        "02-GEG/TOM",
        "08-CROSS-REFERENCE",
        "04-CROSS-REFERENCE",
        "00-MASTER",
    ],
    "default": [
        "02-GEG",
        "08-CROSS-REFERENCE",
        "04-CROSS-REFERENCE",
        "00-MASTER",
    ]
}

for agent in ("gaffer", "ava", "ray", "frank", "nell", "carl"):
    AGENT_FOLDERS[agent] = [f"01-AGENTS-SHARED/{agent.upper()}", "00-MASTER"]

AGENT_FOLDERS["ray"] += ["02-GEG/JAY", "02-GEG/TOM"]
AGENT_FOLDERS["carl"].append("03-MTVC/00-Business-Profile")
AGENT_FOLDERS["gaffer"] += ["04-CROSS-REFERENCE", "08-CROSS-REFERENCE"]

def get_allowed_folders(agent_id: str) -> list:
    return AGENT_FOLDERS.get(agent_id, [])

@dataclass
class VaultNode:
    path: Path
    name: str
    title: str
    content: str
    tags: list = field(default_factory=list)
    links: list = field(default_factory=list)
    backlinks: list = field(default_factory=list)
    metadata: dict = field(default_factory=dict)
    def summary(self, max_chars=500):
        clean = re.sub(r'#+\s+', '', self.content)
        clean = re.sub(r'\[\[([^\]|]+)(?:\|[^\]]+)?\]\]', r'\1', clean)
        clean = re.sub(r'\*+([^*]+)\*+', r'\1', clean)
        clean = re.sub(r'\n{3,}', '\n\n', clean)
        return clean.strip()[:max_chars]

@dataclass
class GraphContext:
    query: str
    primary_nodes: list = field(default_factory=list)
    connected_nodes: list = field(default_factory=list)
    total_found: int = 0
    def to_prompt_context(self, max_tokens=3000):
        sections = [f"=== KNOWLEDGE BASE: '{self.query}' ===\n"]
        seen = set()
        budget = max_tokens * 4
        for node in self.primary_nodes:
            if node.path in seen: continue
            seen.add(node.path)
            sections.append(f"--- {node.title} ---")
            sections.append(node.content[:budget // max(len(self.primary_nodes),1)])
            sections.append("")
        if self.connected_nodes:
            sections.append("--- RELATED ---")
            for node in self.connected_nodes[:8]:
                if node.path in seen: continue
                seen.add(node.path)
                sections.append(f"\n[ {node.title} ]")
                sections.append(node.summary(400))
        sections.append("\n=== END ===")
        return "\n".join(sections)

class ObsidianVaultParser:
    SKIP = {'.obsidian','.git','soul','identity','00-identity','_private','templates','staged','07-learning','06-logs','reviewed-lessons','customers'}
    def __init__(self, vault_path):
        self.vault_path = Path(vault_path)
        self._snapshot = ({}, {}, {})
        self._loaded = False

    @property
    def nodes(self):
        return self._snapshot[0]

    def load(self):
        nodes = {}
        by_name = defaultdict(list)
        machines = {}
        for path in self._find_files():
            node = self._parse(path)
            if node:
                key = path.relative_to(self.vault_path).with_suffix("").as_posix().casefold()
                nodes[key] = node
                by_name[node.name.casefold()].append(key)
                machine = self._machine(node)
                if machine and machine not in machines:
                    machines[machine] = re.compile(r"(?<!\w)" + re.escape(machine) + r"(?!\w)")
        for key, node in nodes.items():
            resolved = []
            for target in node.links:
                target = target.removesuffix(".md").casefold()
                sibling = str(Path(key).parent / target)
                if sibling in nodes:
                    destination = sibling
                elif target in nodes:
                    destination = target
                elif len(by_name.get(target, [])) == 1:
                    destination = by_name[target][0]
                else:
                    continue
                if destination not in resolved:
                    resolved.append(destination)
                    nodes[destination].backlinks.append(key)
            node.links = resolved
        self._snapshot = (nodes, by_name, machines)
        self._loaded = True
        return len(nodes)

    @staticmethod
    def _machine(node):
        return node.metadata.get("machine", "").strip("\"' ").casefold()

    def _find_files(self):
        files = []
        for p in self.vault_path.rglob("*.md"):
            parts = {part.casefold() for part in p.relative_to(self.vault_path).parts[:-1]}
            if parts & self.SKIP: continue
            if p.name.startswith('_'): continue
            files.append(p)
        return sorted(files)
    def _parse(self, path):
        try: content = path.read_text(encoding='utf-8')
        except: return None
        meta, content = self._frontmatter(content)
        if meta.get("status", "").strip("'\" ").casefold() in {"staged", "draft", "unverified"}:
            return None
        title = (re.search(r'^#\s+(.+)$', content, re.MULTILINE) or [None,path.stem])
        title = title if isinstance(title,str) else title.group(1) if hasattr(title,'group') else path.stem
        links = []
        for raw in re.findall(r'\[\[([^\]]+)\]\]', content):
            p = raw.split('|')[0].split('#')[0].strip()
            if p: links.append(p)
        tags = re.findall(r'(?<!\w)#([a-zA-Z][a-zA-Z0-9_/-]*)', content)
        return VaultNode(path=path,name=path.stem,title=title if isinstance(title,str) else path.stem,content=content,tags=list(set(tags)),links=list(set(links)),metadata=meta)
    def _frontmatter(self, content):
        if not content.startswith('---'): return {}, content
        end = content.find('\n---', 3)
        if end == -1: return {}, content
        meta = {}
        for line in content[3:end].splitlines():
            if ':' in line:
                k,_,v = line.partition(':')
                meta[k.strip()] = v.strip()
        return meta, content[end+4:].strip()
    def search(self, query, max_hops=2, max_results=12, agent_id="default"):
        if not self._loaded: self.load()
        nodes, by_name, machines = self._snapshot
        allowed = get_allowed_folders(agent_id)
        ql = query.strip().casefold()
        terms = ql.split()
        mentions = [(a.start(), a.end(), name) for name, pattern in machines.items()
                    for a in pattern.finditer(ql)]
        # "Super Spin Pro" includes "Super Spin"; a single mention selects its full variant.
        requested = {name for start, end, name in mentions
                     if not any(left <= start and end <= right and other != name
                                for left, right, other in mentions)}
        def eligible(node):
            relative = node.path.relative_to(self.vault_path)
            machine = self._machine(node)
            return (not requested or not machine or machine in requested) and any(
                relative.is_relative_to(folder) for folder in allowed
            )
        if not terms or not allowed or max_results <= 0:
            return GraphContext(query=query)
        scored = [(self._score(n,ql,terms), key) for key,n in nodes.items() if eligible(n)]
        scored = [(score,key) for score,key in scored if score > 0]
        scored.sort(key=lambda pair: -pair[0])
        primary = [key for _,key in scored[:min(5, max_results)]]
        seen = set(primary)
        connected = []
        frontier = primary
        for _ in range(max_hops):
            following = []
            for key in frontier:
                for target in nodes[key].links + nodes[key].backlinks:
                    if target not in seen and eligible(nodes[target]):
                        seen.add(target)
                        following.append(target)
            connected.extend(following)
            frontier = following
            if not frontier or len(seen) >= max_results:
                break
        return GraphContext(query=query, primary_nodes=[nodes[key] for key in primary],
                            connected_nodes=[nodes[key] for key in connected[:max_results - len(primary)]],
                            total_found=len(scored))

    def get_node(self, name):
        nodes, by_name, _ = self._snapshot
        key = name.casefold().removesuffix(".md")
        if key in nodes:
            return nodes[key]
        matches = by_name.get(key, [])
        return nodes[matches[0]] if len(matches) == 1 else None

    def _score(self, node, ql, terms):
        s = 0.0
        nl,tl,cl = node.name.lower(),node.title.lower(),node.content.lower()
        if ql==nl: s+=100
        if ql in nl: s+=50
        if ql in tl: s+=40
        if all(t in tl for t in terms): s+=30
        for t in terms:
            if t in nl: s+=15
            if t in tl: s+=10
            if t in cl: s+=min(cl.count(t),10)
        for tag in node.tags:
            if ql in tag.lower(): s+=20
        return s
    def stats(self):
        return {"total_notes":len(self.nodes),"total_links":sum(len(n.links) for n in self.nodes.values()),"most_connected":sorted(self.nodes.values(),key=lambda n:len(n.links)+len(n.backlinks),reverse=True)[:5]}
