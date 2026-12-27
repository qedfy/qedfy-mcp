# Changelog — qedfy-mcp

All notable changes to this project. Versions follow [Semantic Versioning](https://semver.org/). Releases are published to PyPI (qedfy-mcp) from version tags by GitHub Actions with OIDC provenance.

## Unreleased
- ci: CodeQL (SAST), Dependabot, pin all actions by SHA, least-privilege token
- ci(scorecard): pin scorecard-action v2.5.0 by SHA (image moved to ghcr.io), allow manual run
- docs: FAQ, API reference and troubleshooting for agents and developers; star call-out in README
- chore: context7.json ownership file; DeepWiki and OpenSSF Scorecard badges; Scorecard workflow

## 0.1.10 — 2026-12-27
- Pay the enclave directly; never drop a signed payment on 503/429/5xx/charged:false — re-send the same signature, re-sign only after an explicit enclave rejection

## 0.1.9 — 2026-12-26
- Merge gateway 307 + ToolAnnotations (0.1.8) with local qedfy_wallet

## 0.1.7 — 2026-12-26
- Add local non-custodial qedfy_wallet auto-init

## 0.1.4 — 2026-12-23
- Wave 1A: free validate, guard_backing, max_safe_payout, check_horizon, check_safe_usdc

## 0.1.3 — 2026-12-23
- Fix graph.unit USDC_micro (node unit list); unit hint in tool help

## 0.1.2 — 2026-12-22
- guard_payout, policy templates, decision packet, price from 402 offer

## 0.1.0 — 2026-12-22
- Initial release

Security fixes, if any, are listed under the release that contains them. Report vulnerabilities privately: https://github.com/qedfy/.github/blob/main/SECURITY.md
