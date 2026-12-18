"""Main module that defines the cjv command-line logic."""
import click
from pathlib import Path

import cjv_commands
from cityjson.citymodel import CityJSON
import helper_functions.storing as store


class PerCommandArgWantSubCmdHelp(click.Argument):
    """Class to allow for the use of '--help' with any command.

    https://stackoverflow.com/questions/47437472/in-python-click-how-do-i-see-help-for-subcommands-whose-parents-have-required
    """
    def handle_parse_result(self, ctx, opts, args):
        # check to see if there is a --help on the command line
        if any(arg in ctx.help_option_names for arg in args):
            # if asking for help see if we are a subcommand name
            for arg in opts.values():
                if arg in ctx.command.commands:
                    # this matches a sub command name, and --help is
                    # present, let's assume the user wants help for the
                    # subcommand
                    args = [arg] + args
        return super(PerCommandArgWantSubCmdHelp, self).handle_parse_result(
            ctx, opts, args)

@click.group()
@click.pass_context
def cli(ctx):
    """
    A tool for versioning 3D city models.
    """

    root = Path.cwd()
    repository = root / ".cjv"

    if ctx.invoked_subcommand != "init":
        if not repository.is_dir():
            raise click.ClickException(
                "Not a CJV repository. Run 'cjv init' first."
            )

    ctx.obj = {
        "root": root,
        "repository": repository,
        "objects": repository / "objects",
        "refs": repository / "refs", # https://git-scm.com/book/en/v2/Git-Internals-Git-References
        "HEAD": repository / "HEAD"
    }

@cli.command()
@click.pass_context
def init(ctx):
    """
    Initialise a new repository.
    """

    repository = ctx.obj["repository"]

    if repository.exists():
        raise click.ClickException( "A repository already exists.")

    repository.mkdir()

    (repository / "objects").mkdir()
    (repository / "refs" / "heads").mkdir(parents=True)
    (repository / "HEAD").write_text("ref: refs/heads/main\n",encoding="utf-8")

    click.echo(f"Initialised repository in {repository}")

# Data logic
@cli.command()
@click.argument('refs', nargs=-1)
@click.option('--graph', is_flag=True, help='Show commit and parent links.')
@click.pass_context
def log(ctx, refs, graph):
    """Show commit history from HEAD or the given REFS.

    REFS can be commit IDs, branch names, or tag names.
    """
    command = cjv_commands.LogCommand(ctx.obj["repository"], refs, graph)
    try:
        command.execute()
    except (OSError, ValueError) as error:
        raise click.ClickException(str(error)) from error


# Commit logic
@cli.command()
@click.argument("filename", type=click.Path(exists=True))
@click.pass_context
def add(ctx, filename):
    """Add a CityJSON file to the staging area ."""

    repository = ctx.obj["repository"]

    if not repository.is_dir():
        raise click.ClickException(
            "Not a CJV repository. Run 'cjv init' first."
        )

    object_folder = repository / "objects"

    # Process and store the buildings here


@cli.command()
@click.argument('new_version')
@click.option('-a', '--author', prompt='Provide your name', help='name of the author')
@click.option('-m', '--message', help='decsription of the changes')
@click.pass_context
def commit(ctx, new_version, author, message):
    """
    Commit a new version to CityGit based on the NEW_VERSION file.

    NEW_VERSION: New buildings to be added to VCS
    AUTHOR: Author is commit 
    MESSAGE: Message of commit
    """

    if message is None:
        message = click.edit('Write your message here')
        if message is None:
            click.echo("No message provided. Doei!")
            quit()
    new_citymodel = CityJSON.from_file(new_version)

    head = ctx.obj["HEAD"] # HEAD file
    objects = ctx.obj["objects"] # storage location
    refs = ctx.obj["refs"] # refs dir

    branch_path = store.set_branch(head,refs)

    commit_hash = store.get_commit_hash(branch_path)

    command = cjv_commands.CommitCommand(commit_hash,
                                        new_citymodel,
                                        objects,
                                        author,
                                        message)
    
    # New version is committed, changes get return as result
    version, diff_results = command.execute()

    if diff_results is not None:
        if len(diff_results.added) + len(diff_results.removed) + len(diff_results.changed) > 0:

            command = cjv_commands.StoreCommand(new_citymodel, 
                                                diff_results,
                                                objects, 
                                                version)
            commit_name = command.execute()

            try:
                with store.checked_branches({branch_path: commit_hash}):
                    if commit_hash is None:
                        store.write_new_ref(branch_path, commit_name)
                    else:
                        store.replace_branch(branch_path, commit_name)
            except (OSError, ValueError) as error:
                raise click.ClickException(str(error)) from error
            click.echo(f"\n Saving commit...{commit_name}")


@cli.command()
@click.argument('ref')
@click.pass_context
def checkout(ctx, ref):
    """
    Extract a version from a specific commit.

    REF: is a ref to a commit (id, tag or branch name).
    """

    output = ctx.obj["root"]

    versioning = ctx.obj["versioning"]

    version_hash = versioning.resolve_ref(ref)

    version = versioning.get_version(version_hash)

    mapping = version.all_versioned_objects_mapping

    retrieve = cjv_commands.RetrieveCommand(output, mapping)

    retrieve.execute()

    click.echo("\n Storing {output} ...".format(output=output))


# Branch logic
@cli.command()
@click.option('-d', '--delete', is_flag=True, help='Delete BRANCH_NAME.')
@click.argument('branch_name', required=False)
@click.argument('ref', required=False)
@click.pass_context
def branch(ctx, delete, branch_name, ref):
    """List, create, or delete local branches.

    With no arguments, list branches and mark the current branch with *.
    With BRANCH_NAME, create a branch at REF (defaults to HEAD).
    """

    if delete and (branch_name is None or ref is not None):
        raise click.UsageError("Use --delete with exactly one branch name.")

    repository = ctx.obj["repository"]
    try:
        if delete:
            cjv_commands.BranchDeleteCommand(repository, branch_name).execute()
            click.echo(f"Deleted branch '{branch_name}'.")
        elif branch_name is None:
            for name, current in cjv_commands.BranchCommand.list_branches(repository):
                marker = "*" if current else " "
                styled_name = click.style(name, fg="green") if current else click.style(name, fg="black")
                click.echo(f"{marker} {styled_name}")
        else:
            start_ref = "HEAD" if ref is None else ref
            command = cjv_commands.BranchCommand(repository, branch_name, start_ref)
            commit_id = command.execute()
            click.echo(f"Created branch '{branch_name}' at {commit_id}.")
    except (OSError, ValueError) as error:
        raise click.ClickException(str(error)) from error



@cli.command()
@click.option('-c', '--create', is_flag=True, help='Create BRANCH_NAME before switching.')
@click.argument('branch_name')
@click.argument('ref', required=False)
@click.pass_context
def switch(ctx, create, branch_name, ref):
    """Switch the current branch to BRANCH_NAME.

    With --create, start the new branch at REF (defaults to HEAD).
    """
    command = cjv_commands.SwitchCommand(ctx.obj["repository"], branch_name,
                                         create=create, ref=ref)
    try:
        command.execute()
    except (OSError, ValueError) as error:
        raise click.ClickException(str(error)) from error

    if create:
        click.echo(f"Switched to new branch '{branch_name}'.")
    else:
        click.echo(f"Switched to branch '{branch_name}'.")


@cli.command()
@click.option('-a', '--annotate', is_flag=True, help='Create an annotated tag.')
@click.option('-m', '--message', help='Message for an annotated tag.')
@click.argument('tag_name')
@click.argument('ref', default='HEAD', required=False)
@click.pass_context
def tag(ctx, annotate, message, tag_name, ref):
    """Tag the commit at REF (defaults to HEAD).

    Create a lightweight tag by default. Use -a with -m for an annotated tag.
    """
    command = cjv_commands.TagCommand(ctx.obj["repository"], tag_name, ref,
                                      annotate=annotate, message=message)
    try:
        commit_id = command.execute()
    except (OSError, ValueError) as error:
        raise click.ClickException(str(error)) from error

    kind = "annotated" if annotate else "lightweight"
    click.echo(f"Created {kind} tag '{tag_name}' at {commit_id}.")


# Merge command now does merges based on hash
# In the future it should check changes to geometry and attributes.
@cli.command()
@click.argument('source')
@click.argument('dest_branch', default='main')
@click.option('-a', '--author', help='Author of a merge commit.')
@click.option('--expect', help='Source and destination commit IDs from the conflict report.')
@click.option('--resolve', multiple=True, metavar='ID=CHOICE',
              help='Resolve a feature with source, destination, or delete. Requires --expect.')
@click.pass_context
def merge(ctx, source, dest_branch, author, expect, resolve):
    """Merge a local branch or full commit ID into DEST_BRANCH (default: main).

    The merge compares stored feature hashes. To resolve a conflict, retry
    with the reported --expect value and a --resolve choice for each feature.
    """
    command = cjv_commands.MergeBranchesCommand(
        ctx.obj["repository"], source, dest_branch, author=author,
        resolutions=resolve, expected_tips=expect,
    )
    try:
        command.execute()
    except (OSError, ValueError) as error:
        raise click.ClickException(str(error)) from error


@cli.command()
@click.argument('dest_ref')
@click.argument('source_ref')
@click.pass_context
def diff(ctx, dest_ref, source_ref):
    """Show changes from SOURCE_REF to DEST_REF.

    Both refs can be HEAD, branch names, tag names, or full commit IDs.
    """
    command = cjv_commands.DiffCommand(ctx.obj["repository"], dest_ref, source_ref)
    try:
        command.execute()
    except (OSError, ValueError) as error:
        raise click.ClickException(str(error)) from error

    
if __name__ == "__main__":
    cli()
