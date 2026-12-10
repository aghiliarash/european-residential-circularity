# Publishing this package on GitHub and Zenodo

1. Replace the placeholders: `GITHUB-USERNAME` in `CITATION.cff`, and your ORCID in `CITATION.cff` (uncomment the `orcid` line) and in `.zenodo.json` (`"orcid": "0000-0000-0000-0000"` inside the creator entry).
2. Create an empty public GitHub repository named `european-residential-circularity-dmsa-tea`, then from this folder:
   ```bash
   git init
   git add .
   git commit -m "Release v2.1.0"
   git branch -M main
   git remote add origin https://github.com/GITHUB-USERNAME/european-residential-circularity-dmsa-tea.git
   git push -u origin main
   ```
3. Sign in to https://zenodo.org with GitHub, open the GitHub settings page in Zenodo and switch the repository on.
4. On GitHub, create a release with tag `v2.1.0`. Zenodo archives it and mints a version DOI plus a concept DOI (the concept DOI always resolves to the latest version).
5. Copy the DOI into the manuscript's Data availability statement and into `README.md`, and add a DOI badge if you wish.
6. Before acceptance you can keep the repository private and share a Zenodo reserved DOI instead; make both public on acceptance.
