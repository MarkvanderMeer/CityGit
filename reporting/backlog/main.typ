= Backlog decisions 

== Monday 09-11

I converged all feedback in one document for clarity.

I started with the Storage system: Succesfully convert a CityJSON file to a CityJSONSeq file and create a JSON file per feature.

== Tuesday 10-11

I created a workflow for CityGit when applied to 3D-Bag.

I did research on how Git creates and stores its blobs

== Wednesday 11-11

I improved the workflow for CityGit, writing down 2 alternative flows + evaluation criteria.

Json Patches are useful for detecting attribute change, not for vertices and boundaries.

LFS is not really needed in my case, but Packfiles can be. It stores a delta compression reducing storage size. Might be interesting to measure total file size in ratio against compressed file size

A iteration of a building will be referred to the first entry. 

File names will be hashed and file content will be compressed

== Thursday 12-11

Hashing and compressing CityJSONfeatures is nearly done. Have to merge header with rest of files.

== Monday 16-11 

I succeeded in creating the hashes of cityfeatures and store them separetly. For comparrison the file size of the normal cityfeature and compression are calcuted and are presented as a file_size_normal / file_size_compression. 

I made a start on converting vCityJSON to Cityjson that is used for the cjseq

== Wednesday 18-11 

I wrote down a MVP and a maximum or ideal scenario of what my result should look like.

I realised that converting cityjson --> vcityjson --> cityjson is unnecessary. Hence, the store command does not have to be used and automatic storage takes place when commiting a file. When commiting a new file, the cityobject automatically get stored to storage. Either the hash works on uniques or the cityobject that change have to be used for storage. 

I thouroughly read the CommitCommand, trying to understand the data flow and how a new commit is created and evaluated. I will use the change results for storage. 

== Thursday 19-11

The 'added' and 'changed' buildings get added to the storage, which is intended use. Their hash values are generated based on the cityjsonfeature instead of the hash given at the versionedcityobject. Have to deal with that. The blob.split method doesn't really include a citymodel, but now that i finally start to understand the logic of the versioning and citymodel class i can add that too. 

Next step is to show the active cityobjects in the vcityjson instead of all. 

== Friday 20-11

CityJSONFeatures > CityJSON when storing individual cityobjects. The features take up a little bit less space and I can use the cjseq library to convert instead of making my own conversions + vertex/indices mapping.

Note for self: I modified the cjv.py file such that it only deals with top level cli stuff and modified the StoreCommand in cjv_commands that it executes a long list of code. Currenty the data to be stored is still taken from the file and not the modified new_citymodel. The notes i wrote mean I want to extract the versionedcityobjects and like their name/hash to the cityjsonfeatures hash or smth.


== Monday 23-11

I removed the vertex / indices handler for vcityjson, as it was conflicting with storage. The files stored in local folder are now correctly labeled per hash. They are still overwritten and code can be made more flawless, but that's for another day. In cjv_commands it stores the actual 'added' and 'changed' buildings from the citymodel and not from the file.

== Tuesday 24-11

I investigated how data / objects get added and printed to the vCityJSON. Changed the CommitCommand such that it only shows the cityobjects in the vcityjson which are in the most recent main branch and made sure that it does not overwrite itself constantly. In order to detect change 2 versions get compared, if there is no change the version will not be added to the main branch, but the data was already added to the version object before the empty return statement. 

Made a minor start to the retrieve data from storage and checkout part, but nothing really yet.

== Wednesday 25-11

I was able to decompress files after a while. Need to add a few more tests and understand how it works. I'm able to make a file with all cityjson features. Next step is to convert it back to cityjson, but need to make sure that input is correct.

== Thursday 26-11

Tried to get the properties innformation to load as a separate file. Will use it get correct conversion to cityjson. Sinngle empty line get printed which leads to error, but rewriting of method was succesfull?

== Friday 27-11

Had a meeting with my supervisors who gave me some things to think about and to possibly add. 

Conversion on checkout nearly complete. I've added the properties header to a jsonl file. I think it also works for multiple files. Or at least i've thought about it when there are multiple property headers. In my notebook there is a todo of things to do next. I think i'm on the right track.

== Monday 30-11

I made a task list and finished the conversions from jsonl to json. The checkout command now succesfully works, although im yet tot test for multiple property files. From the command line 'cjv' can now be ran instead of 'python cjv.py'. I started the research of what to do with the git folder.

== Tuesday 01-12

I started rewriting the vCityJSON and making a single repository. Right now I have a repository class, but im unsure if I want to keep that. The cli module and init module now deal with the logic for initialising a new project. I'm also unsure yet how i want to keep existing citymodel/version logic within the new structure. Next few steps include dealing with the repository class and getting all commands to run. 

== Wednesday 02-12

I decided to drop the idea of a repository class for now. I've been testing with the commit command what to do,m but it uses the click.pass_context to get the content object and access file locations + versioning information. I think I want the Versioning class to contain all versioning information, specifically the data of versions. CityObjects are still in tact on the lower level and my idea now is to still use a citymodel per version (might drop it later). If the commit class turns out succefull, then I can implement the same principles for the other commands and think how to store relevant information in the .git folder.

== Monday 07-12

Got off to a slow start. But made a simple storing operation flow of blob->tree->commit and implemented this in cjv_commands StoreCommand. TreeObject and CommitCommand were added to the storage.py file. I completely removed the versioning class and still have to figure out how the rest will still function. I believe the commit/checkout command will work fairly soon, but unsure how long rewriting the other commands will take. 

== Tuesday 08-12

The commit command is nearly working in full. I dealt with retrieving the commit information before doing the 2 commits comparison. It's (hopefully) dealing with the first commit situation. Possibly I will add a repository class in the future to deal with the path logic and writing to and from HEAD/refs. Still deciding if a version should contain a citymodel or not. Managed to add codex to my vscode :)

== Wednesday 09-12 

Lot of fucking around, but I think it nearly works to commit multiple versions. Working still witht he version and commit classes. Have to define them afterwards, what makes sense at all. 

== Thursday 10-12

I cleared the structure and wrote it on paper. Most of it is correct. Commitcommand class nearly works, only have to deal with 1st and 2nd commits. Minor errors have to dealt with and then it should be okay. For next week I have to restructure the TODO list and my code. Maybe finally commit something.

== Friday 11-12

Only had 1.5 hours to do something. I realised the Features are stored per parent + child, so one entity in storage is the PAND and PAND-01. Hence, I modified the the mapping such that the children's name is the hash of the parent. Next thing to work on is the change detection. Suggestion from Hugo is to use a LLM to rewrite all other command that are less relevant. 

First thing next week:
- Clean TODO's (update them)
- Start on change detection
- Figure out how to use LLM to write other commands.

== Tuesday 15-12

I completed the change detection! I can run multiple commits and it correctly detects the change. Next thing is I want to clean my code, see where i can remove code or reuse. Modify varible names for them to make more sense and check if i can reduce computational laod (where possible). Only geometric change detection works, the attribute change detection still needs to be implemented.

== Wednesday 16-12

I started cleaning my code, did a overhaul of the util function and make some more helper functions. I now succefully deal with temporary files and also not store files if exevution fails. Facing one more problem, which is that im using the mapping of new verion to define the if name's and and 'unchanged' building has a different id then in previous version. For tomorrow I'll first deal with fixing the error and then improve retrieving blobs.

== Thursday 17-12

I solved the problem from yesterday, so commiting is now done succesfully. Maybe I'll let AI rewrite it such that it is similar (with error checks and use of functions) than other commands. I asked AI to write cjv log, cjv branch, cjv switch, cjv diff and cjv tag. Cjv merge is next on the board. Generally today I wrote down some of the things I still need to work on for my thesis. Good day.