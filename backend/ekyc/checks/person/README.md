# checks/person: group B

**Owner:** M2.

#5 face match (InsightFace ArcFace, cosine; threshold on the LFW tuning split), #6 liveness
(Silent-Face MiniFASNet), #7 deepfake (pretrained HF checkpoint, **report-only**: policy R2b
never makes it RED on its own), #9 duplicate face (pgvector nearest neighbour).

**Contract:** one `CheckResult` per check; embeddings go to pgvector and the result holds a
reference. Tuning identities never appear in the L2 applicant set (eval-plan §1.1).
