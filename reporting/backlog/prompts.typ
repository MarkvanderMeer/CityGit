DIFFERENT MERGE SCENARIOS.

For your CityJSON versioning tool, I would implement merging at two different levels:

- **Commit level:** determine how two branches relate to each other using their parent commits.
- **CityObject level:** determine how individual buildings or other CityObjects have changed and whether those changes can be combined.

The important concept is a **three-way merge**. You do not simply compare the two latest versions; you also compare them to their common ancestor.

## **1. Merge scenarios at commit level**

There are five main scenarios that your merge class should recognise.

Scenario 1 — Already up to date

The feature branch is already an ancestor of your current branch. All its changes are already included.

Action: do nothing. No new commit is required.

Scenario 2 — Fast-forward merge

Your current branch is an ancestor of the feature branch. There are no divergent changes.

Action: move the main branch reference to C and update the working model. No new commit is required.

Scenario 3 — Three-way merge without conflicts

Both branches have diverged from common ancestor A, but their changes are compatible.

Action: create a new merge commit F with parents C and E.

Scenario 4 — Three-way merge with conflicts

Both branches have made incompatible changes to the same CityObject.

Action: record the conflicts and require resolution before creating the merge commit.

Scenario 5 — Unrelated histories

The two branches originate from completely independent histories.

Action: reject the merge by default. You could later support an explicit allow-unrelated-histories option.

## **2. Three-way merge at CityObject level**

This is where your versioning tool becomes different from Git. Rather than comparing individual lines of text, you can compare CityObject IDs and their corresponding hashes.

You need three versions:

```
base = common_ancestor.versionours = current_commit.versiontheirs = target_commit.version
```

Assuming each version contains a mapping like:

```
{    "building_1": "hash_1",    "building_2": "hash_2",    "building_3": "hash_3"}
```

You can determine what happened to each building by comparing the hashes across the three versions.

### **All possible CityObject merge scenarios**

In the following table, `A`, `B` and `C` represent different hashes of the same CityObject. A dash means the object does not exist in that version.

| Scenario                        | Base | Ours | Theirs | Result   |
| ------------------------------- | ---- | ---- | ------ | -------- |
| Unchanged                       | A    | A    | A      | A        |
| Modified by us                  | A    | B    | A      | B        |
| Modified by them                | A    | A    | B      | B        |
| Both modified identically       | A    | B    | B      | B        |
| Both modified differently       | A    | B    | C      | Conflict |
| Added by us                     | –    | A    | –      | A        |
| Added by them                   | –    | –    | A      | A        |
| Both added identically          | –    | A    | A      | A        |
| Both added differently          | –    | A    | B      | Conflict |
| Deleted by us                   | A    | –    | A      | Delete   |
| Deleted by them                 | A    | A    | –      | Delete   |
| Both deleted                    | A    | –    | –      | Delete   |
| Modified by us, deleted by them | A    | B    | –      | Conflict |
| Deleted by us, modified by them | A    | –    | B      | Conflict |

The nice thing is that you can cover all these scenarios with just **three comparison rules and a conflict fallback**.

## **3. Implementing the three-way merge**

You don't actually need to write a separate condition for every scenario in the table.

```
def merge_objects(base, ours, theirs):    merged = {}    conflicts = {}    object_ids = set(base) | set(ours) | set(theirs)    for object_id in sorted(object_ids):        b = base.get(object_id)        o = ours.get(object_id)        t = theirs.get(object_id)        if o == t:            # Both versions are identical            result = o        elif o == b:            # Only theirs has changed            result = t        elif t == b:            # Only ours has changed            result = o        else:            # Both have changed differently            conflicts[object_id] = {                "base": b,                "ours": o,                "theirs": t            }            continue        if result is not None:            merged[object_id] = result    return merged, conflicts
```

Using `None` for nonexistent CityObjects means that additions and deletions are automatically handled by the same logic. This assumes `None` is never a valid stored hash.

### **Interactive example**

Change the state of a single building in each version to see how the merge algorithm responds.

Base

Hash A

Ours

Hash B

Theirs

Hash A

## **Use hash B**

Only the current branch changed the object.

## **4. Finding the common ancestor**

This is where the `parents` property of your `CommitObject` becomes important.

Imagine the following commit history:

You can traverse the commit history backwards using the parent hashes.

```
def get_ancestors(commit_hash, storage):    ancestors = set()    queue = [commit_hash]    while queue:        current = queue.pop()        if current in ancestors:            continue        ancestors.add(current)        commit = storage.get_commit(current)        queue.extend(commit.parents)    return ancestors
```

You can then find all common ancestors:

```
ours_ancestors = get_ancestors(ours_hash, storage)theirs_ancestors = get_ancestors(theirs_hash, storage)common = ours_ancestors & theirs_ancestors
```

However, you don't want just any common ancestor. You want the **best common ancestor**, also called the merge base.

A common ancestor is a merge base if it is not an ancestor of another common ancestor.

This distinction becomes particularly important once you have merge commits with multiple parents. Your commit history is then a **directed acyclic graph (DAG)** rather than a tree.

In more complicated histories, multiple valid merge bases can exist. For your first implementation, I would detect this situation and reject the merge rather than arbitrarily selecting one.

## **5. Structure of your merge class**

I would separate the merge logic from the storage and repository operations.

```
class Merge:    def __init__(self, ours_hash, theirs_hash, storage):        self._ours = ours_hash        self._theirs = theirs_hash        self._storage = storage    def get_ancestors(self, commit_hash):        ...    def find_merge_base(self):        ...    def get_merge_type(self):        ...    def merge_objects(self, base, ours, theirs):        ...    def compute(self):        ...
```

I would also introduce a result class, similar in concept to a version diff result.

```
from dataclasses import dataclass, fieldfrom enum import Enumclass MergeType(Enum):    UP_TO_DATE = "up_to_date"    FAST_FORWARD = "fast_forward"    THREE_WAY = "three_way"    CONFLICT = "conflict"    UNRELATED = "unrelated"    MULTIPLE_BASES = "multiple_bases"@dataclassclass MergeResult:    merge_type: MergeType    base: str | None = None    objects: dict = field(default_factory=dict)    conflicts: dict = field(default_factory=dict)    parents: list[str] = field(default_factory=list)
```

This allows your merge class to calculate a result without immediately modifying the repository.

## **6. Complete merge workflow**

Unrelated histories and unsupported multiple merge bases should exit with an error before merging objects.

For a successful three-way merge, your new commit would contain:

```
parents = [ours_hash, theirs_hash]
```

The order matters: the first parent represents the branch you are currently on, and the second represents the branch you are merging into it.

## **7. Additional scenarios specific to CityJSON**

There are also scenarios that Git does not inherently need to understand, but that are important for your versioning tool.

| Scenario                                    | Potential problem                                                                     |
| ------------------------------------------- | ------------------------------------------------------------------------------------- |
| Parent building deleted                     | Child objects may still reference the deleted building.                               |
| Child building part modified                | Its parent relationship or stored feature hash may need updating.                     |
| Same building renamed                       | Could be interpreted as a deletion and an addition.                                   |
| Different CityJSON transforms               | Stored coordinates may no longer be compatible.                                       |
| Different coordinate reference systems      | Objects cannot necessarily be combined directly.                                      |
| Geometry and attributes modified separately | An object-level merge reports a conflict even though the changes might be compatible. |
| Different metadata                          | You need to determine which metadata to retain or reconstruct.                        |

For instance, consider two users modifying the same building:

**Ours**

Modified roof geometry

**Theirs**

Modified building attributes

Hash-level merge

Conflict

Attribute/geometry-level merge

Potentially compatible

You could eventually implement multiple levels of merging:

- **Level 1:** CityObject hash-based merging.
- **Level 2:** Attribute and geometry separation.
- **Level 3:** Individual attribute merging.
- **Level 4:** Semantic or geometric merging.

For now, I would treat CityObjects (or complete stored features, depending on your storage granularity) as atomic objects.

## **8. What I would implement first**

### **Implementation checklist**

0/10

Find all ancestors of a commit

Determine the best common ancestor

Detect already-up-to-date merges

Implement fast-forward merges

Implement three-way hash comparison

Detect and report conflicting CityObjects

Validate parent-child relationships

Create merge commits with two parents

Update the working model and branch reference safely

Implement conflict resolution and merge abort

One final architectural recommendation: **keep&#x20;**`Merge.compute()`**&#x20;read-only**. Let it produce a `MergeResult`, and only let your repository or CLI logic write to storage, reconstruct the working CityJSON model and update the branch reference once the merge has been successfully calculated and validated.

This also makes your merge class considerably easier to unit test. The proposed structure assumes complete snapshots containing object-to-hash mappings, and object-level conflict resolution; it does not yet attempt automatic geometric merging or reproduce Git's more advanced multiple-ancestor merge strategies.