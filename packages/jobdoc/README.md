# dsy-jobdoc

The job document: its models, the strict loader and the finding type that the validator reports.
The owning contract is [job](../../contracts/job/README.md).

## Entry points

- `parse_document`: loads a document and raises `DocumentInvalid` with its `Issue` list.
- `Document` and `Placeholder`: the models.
- `profile.py` and `profile_files.py`: the profiles that bound a document, and their loader.
- `schemagen.py`: regenerates the job schema under the contract.

## Commands

```sh
nix develop -c uv run --frozen pytest packages/jobdoc -q -rs
```
