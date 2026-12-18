"""Module to manipulate history graphs for cjv."""
import click
import networkx as nx

from helper_functions.storing import read_commit

def read_history(objects, tips):
    """Read the commit graph reachable from tips, with edges from child to parent."""
    pending = list(tips)
    commits = {}
    dag = nx.DiGraph()
    while pending:
        commit_id = pending.pop()
        if commit_id in commits:
            continue
        commit = read_commit(objects, commit_id)
        commits[commit_id] = commit
        parents = commit.get("parents", [])
        dag.add_node(commit_id)
        dag.add_edges_from((commit_id, parent) for parent in parents)
        pending.extend(parents)
    if not nx.is_directed_acyclic_graph(dag):
        raise ValueError("Commit history contains a cycle.")
    return dag, commits


def ordered_history(objects, tips):
    """Return reachable commits with children before parents and newer dates first."""
    dag, commits = read_history(objects, tips)

    dates = sorted(commits, key=lambda commit_id: commits[commit_id]["date"],
                   reverse=True)
    date_order = {commit_id: index for index, commit_id in enumerate(dates)}
    ordered = nx.lexicographical_topological_sort(dag, key=date_order.get)
    return [(commit_id, commits[commit_id]) for commit_id in ordered]


def print_history(commits, graph=False, *, head_id=None, head_ref=None):
    """Print an ordered commit history with optional parent links."""
    head_label = "HEAD"
    if head_ref is not None:
        head_label += f" -> {head_ref.removeprefix('refs/heads/')}"

    if not commits:
        print("No commits yet.")
        if head_ref is not None:
            print(head_label)
        return

    marker = "* " if graph else ""
    margin = "| " if graph else ""
    for commit_id, commit in commits:
        commit_hash = click.style(commit_id, fg="bright_yellow", bold=True)
        decoration = f" ({head_label})" if commit_id == head_id else ""
        click.echo(f"{marker}commit {commit_hash}{decoration}")
        print(f"{margin}Author: {commit['author']}")
        print(f"{margin}Date:   {commit['date']}")
        print(margin.rstrip())
        for line in commit["message"].splitlines():
            print(f"{margin}    {line}" if line else margin.rstrip())
        if graph:
            for parent in commit.get("parents", []):
                parent_hash = click.style(parent, fg="bright_yellow", bold=True)
                click.echo(f"|-- {parent_hash}")
        print()
