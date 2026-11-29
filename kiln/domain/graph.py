from .schemas import Registry, Issue

def closure(roots: list[str], registry: Registry):
    ordered, active, done, issues = [], [], set(), []
    def visit(node):
        if node in active:
            issues.append(Issue(code='CYCLE',message='Circular dependency',witness=active+[node])); return
        if node in done: return
        if node not in registry.capabilities:
            issues.append(Issue(code='UNKNOWN',message=f'Unknown capability {node}',witness=active+[node])); return
        active.append(node)
        for dep in sorted(registry.capabilities[node].dependencies): visit(dep)
        active.pop(); done.add(node); ordered.append(node)
    for node in sorted(set(roots)): visit(node)
    return ordered, issues
