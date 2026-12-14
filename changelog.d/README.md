# Changelog files

Every pull request with a user-visible change adds one file here. Do not edit `CHANGELOG.md` for it: a shared line
there conflicts with every other open pull request.

Name the file after your branch, in lower case with dashes: `changelog.d/my-change.md`.

```
### Section title
- Added: one bullet, may continue on indented lines
  like this.
```

- The first line is `### ` and a title. Use a title that is already in `[Unreleased]` to add to that section.
- Then one or more `- ` bullets, with no blank lines between them. Indent continuation lines by two spaces.
- Check it: `python3 scripts/build-changelog.py --check`

At release, before the tag: `python3 scripts/build-changelog.py --release` moves every file into `CHANGELOG.md` under
`[Unreleased]` and deletes it. The tag build fails while files are left here.
