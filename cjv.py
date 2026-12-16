"""Main module that defines the cjv command-line logic."""
import click
from pathlib import Path

import cjv_commands
from cityjson.citymodel import CityJSON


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


# Rewrite
@cli.command()
@click.argument('refs', nargs=-1)
@click.option('--graph', is_flag=True, help='show history as graph')
def log(refs, graph):
    """Prints the history of a versioned CityJSON file.

    REFs is a list of refs (ids, tags or branch names)
    """
    if len(refs) == 0:
        refs = ["main"]
    def processor(citymodel):
        command = cjv_commands.LogCommand(citymodel, refs, graph)
        command.execute()
    return processor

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

@cli.command()
@click.argument('dest_ref')
@click.argument('source_ref')
def diff(dest_ref, source_ref):
    """Show the differences between two commits."""
    def processor(citymodel):
        command = cjv_commands.DiffCommand(citymodel, dest_ref, source_ref)
        command.execute()
    return processor

@cli.command()
@click.argument("output", required=False)
@click.pass_context
def rehash(context, output):
    """Recalculate all object and commit ids as hashes."""
    if output is None:
        output = context.obj["filename"]
    def processor(citymodel):
        command = cjv_commands.RehashCommand(citymodel, output)
        command.execute()
    return processor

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

    branch = head.read_text().strip().removeprefix("ref: refs/heads/") # 'main'

    refs = ctx.obj["refs"] # refs dir
    branch_path = refs / "heads" / branch # Path to commit message

    commit_hash = (
        branch_path.read_text().strip() 
        if branch_path.exists() # First commit
        else None
    )

    command = cjv_commands.CommitCommand(commit_hash,
                                        new_citymodel,
                                        objects,
                                        author,
                                        message)
    
    # New version is committed, changes get return as result
    version, diff_results = command.execute()

    if diff_results is not None:
        if len(diff_results.added) + len(diff_results.removed) + len(diff_results.changed) > 0:

            store = cjv_commands.StoreCommand(new_citymodel, 
                                            diff_results, 
                                            objects,
                                            version)
            commit_name = store.execute()

        # Overwriting to ouput file.
        branch_path.write_text(f"{commit_name}\n")
        click.echo(f"\n Saving commit...{commit_name}")

def print_branches(ctx, param, value):
    """Lists the branches available in the file"""
    def list_processor(citymodel):
        click.echo("The following branches are available:")

        for b in citymodel.versioning.branches:
            click.echo(f"- {b}")

    process_pipeline(list_processor, ctx.obj["filename"])

    ctx.exit()

@cli.command()
@click.option('-d', '--delete', is_flag=True, help="delete the branch")
@click.argument('branch_name')
@click.argument('ref', default='main', required=False)
@click.option('-o', '--output')
@click.option('--list-branches', is_flag=True, help="list all branches")
@click.pass_context
def branch(context, delete, list_branches, branch_name, ref, output):
    """Create or delete branches.

    BRANCH is the name of the branch.

    REF will be used as base if a branch is
    created (default is 'main', if not provided)
    """
    if output is None:
        output = context.obj["filename"]

    def delete_processor(citymodel):
        command = cjv_commands.BranchDeleteCommand(citymodel, branch_name, output)
        command.execute()

    def create_processor(citymodel):
        command = cjv_commands.BranchCommand(citymodel, ref, branch_name, output)
        command.execute()

    if delete:
        return delete_processor
    elif list_branches:
        click.echo("Here are the branches:")
    else:
        return create_processor

@cli.command()
@click.argument('source_branch')
@click.argument('dest_branch', default = 'main')
@click.option('-a', '--author', prompt='Provide your name', help='name of the author')
@click.option('-o', '--output')
@click.pass_context
def merge(context, source_branch, dest_branch, author, output):
    """Merges a branch to another one.

    SOURCE_BRANCH is the branch to merge.

    DEST_BRANCH is the branch to get the changes
    of SOURCE_BRANCH (default is 'main')
    """
    if output is None:
        output = context.obj["filename"]

    def processor(citymodel: 'VersionedCityJSON'):
        command = cjv_commands.MergeBranchesCommand(citymodel,
                                                source_branch,
                                                dest_branch,
                                                author,
                                                output)
        command.execute()

        citymodel.save(output)

    return processor

    
if __name__ == "__main__":
    cli()
