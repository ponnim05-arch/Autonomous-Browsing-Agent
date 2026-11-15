# GitHub Activity Generator (Local Demo Copy)

This is a local-only adaptation of [Shpota/github-activity-generator](https://github.com/Shpota/github-activity-generator), licensed under Apache-2.0. It generates synthetic dated commits in a new Git repository for isolated demonstrations and testing.

The remote-repository option has been removed. This copy cannot configure a remote or push commits. By default, generated commits use the local identity `Local Demo <local-demo@example.invalid>` rather than your global Git identity.

## Usage

Run the script from an empty scratch directory so the generated repository stays separate from this project:

```powershell
python C:\path\to\Auto\scripts\github-activity-generator\contribute.py --days_before=0 --days_after=1 --frequency=100 --max_commits=1
```

The script creates a `repository-<timestamp>` directory in the current working directory. Do not publish or use synthetic commit history to misrepresent actual work or professional contributions.
