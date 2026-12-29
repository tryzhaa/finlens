# Deploy

Not yet done: these steps need your AWS account and cost money. Everything runs on one small EC2 instance.

1. In the AWS console create a **budget alarm** first (Billing, Budgets), for example at USD 10 a month.
2. Start an instance (Ubuntu, 4 GB RAM or more, 20 GB disk). Open ports 80 and 443 only; use SSM or restrict
   port 22 to your address.
3. Point a domain name at it. HTTPS needs one.
4. On the instance install Docker and Ollama, then `ollama pull nomic-embed-text` (search embeddings).
   Ollama must listen where containers can reach it (`OLLAMA_HOST=0.0.0.0`), which is why port 11434 must stay
   closed in the security group.
5. Clone the repository and write `.env` (never commit it):

   ```bash
   FINLENS_DOMAIN=finlens.example.com
   FINLENS_USERS=demo:<a long random password>,reviewer:<another>
   POSTGRES_PASSWORD=<long random>
   FINLENS_ASK_PASSWORD=<long random>
   FINLENS_LLM=hosted
   ANTHROPIC_API_KEY=<your key>
   FINLENS_DAILY_CAP_USD=1
   ```

6. `docker compose -f docker-compose.yml -f deploy/compose.public.yml --profile app up -d --build`
7. Check `https://<domain>` from a signed-out browser.

Upgrading a database from before the review fixes: purchase orders accepted then came from uploads with no
second person, so check the `purchase_orders` table.

Limits to set as well: a monthly spend limit on the model account (the app's daily cap rests on its own price
table and holds within one API process), and stop the instance when the demo is not needed. Never publish the
API's port: it trusts the visitor address the web page passes on.

The hosted model (`claude-haiku-5-5`) has **not been scored**. Scores in `evals/` are for the local
`qwen2:7b`. Run the evaluations with it before quoting any number for the deployed demo.
