# Code
## Storage system
- [] Make a CityJSON file merger (see last bit of code from retrieve command)
- [] Implement a PackFile
- [x] Decide if I want to store per PAND or PAND-01 (and possibly implement)
- [ ] Investigate: io python library to deal with data streams in memory

## Git
  - [x] Automate all path files automatically (16-12)
    - [ ] Improve RetrieveCommand
     
- [ ] Rewrite all git commands in cjv.py
  - [ ] Rewrite all command logic in cjv_commands.py
    - [ ] Use LLM 
  - [x] Make the CommitCommand work
- [x] Investigate: make repository class to deal with reading and writing of repo info
- [ ] Modify the Version class correctly
  - [ ] Deal with branches
  - [ ] Deal with tags
  - [ ] Deal with parents
- [ ] Create the git clone command
- [ ] Implement a git add command

## General coding
- [] Make code clean 
    - [x] Cover all written code and change to useful parameter names 
    - [ ] Write comments for function definitions using LLM.
    - [x] Aim for dedepulication and re-use of methods
    - [x] Deal with temporary files (see tempfile python library)
- [] Investigate: How to deal with geometrytemplate, material & extension
- [] Allow a jsonl file to be used when commiting. (format neutrality) 
- [] Investigate: How can this be run / used outside of my Github environment (GUI etc.)
- [ ] Rename all instances of cjv to cgit
- [ ] What do tags do?
- [x] Research: which files should commonly reference the util file?
- [x] Only store one properties, how to keep track of that?

## Evaluation
- [] Measure storage diff
- [] Measure computational speed
- [ ] Run code on 3DBAG tiles
  - [ ] Prepare 3DBAG datasets
- [ ] Write test cases for functions

## Misc
- [x] Add chatgpt coding agents to vscode
  - [ ] Run it to create comments and parameter information for all functions.

## Change Detection
- [ ] Implement change detection
  - [x] Add Hausdorff
  - [ ] Investigate PoLiS
  - [ ] Add JSON Patches

# Reporting
## Midterm (27-01)
- [] Make a structure for the final report
- [ ] Decide which parts of kick off document I should keep for final report 
- [ ] Make presentation


# Communication
## Meetings
  - [ ] Make presentation slide to show progress



