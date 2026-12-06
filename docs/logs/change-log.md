# Change log

> What shipped to the deployed URL, per tag.

| Version / tag | Date | Changes | Checkpoint | Deployed by |
|---|---|---|---|---|
| v0.9 | 2026-11-25 | Demo hosts live on the named Cloudflare Tunnel `ekyc-demo`: https://ekyc-test.adap.vn (applicant) and https://admin-ekyc-test.adap.vn (staff), both to the one backend | | Nguyễn Ngọc Quang |
| v1.0 | | First deploy on the host, for the rehearsal and the demo | C4 | |
| `2c9480a` | 2026-12-06 | First automatic deploy (D-061): #131 eval rehearsal and pilot report, #132 KYC case page column, #133 continuous deployment. EC2 fast-forwarded from `e5e2bb8`; image rebuilt, private check passed (9 Triton models), both public hosts 200 | | `deploy` workflow, run 47662408007 |
