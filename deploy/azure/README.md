# Parts Desk on Azure Container Apps

Parts Desk runs on one small server with 1 CPU and 2 GB of memory. It stops about five minutes after the last request
and starts again on the next visit. The first page of the demo then takes about four seconds. The same container can be
two things:

| | Public demo | Full app |
| --- | --- | --- |
| Who can use it | Everybody, without signing in | Inspectors, with the operator token |
| What it does | Finds the part and checks its papers | The same, and it plans, remembers and doubts itself |
| Where inspections are | In the browser of each visitor. The server keeps nothing | In your Postgres database, with the photos |
| What you need | An Azure account | An Azure account and a database |
| File | [demo.bicep](demo.bicep) | [main.bicep](main.bicep) |

You can start with the demo and add the full app later. GitHub compiles both files on every push, and tests the same
container as both, with the same CPU and memory. [This demo](https://parts-desk-demo.calmbush-d604ad0e.japaneast.azurecontainerapps.io)
runs on Azure. Nobody has tried the full app there yet.

You do not have to install anything: every command below also works in the browser, in
[Azure Cloud Shell](https://shell.azure.com) (choose Bash).

## Before you start

**The image.** GitHub checks every push to `main` and then publishes the image that passed. Open the
[latest run](https://github.com/kacytran1122/parts-desk/actions/workflows/ci.yml?query=branch%3Amain+is%3Asuccess) and
copy the name of the image from its summary. The name ends with `@sha256:` and 64 characters, so you get exactly the
image that was checked. If the summary says that the image cannot be downloaded, follow what it says first.

**The region.** The commands use `eastus`. Take the region closest to the people who will use it. Some accounts, such as
those of students, may only use a few regions, and Azure refuses the others with `RequestDisallowedByAzure`. The
[portal](https://portal.azure.com) lists yours under **Policy → Assignments → Allowed resource deployment regions**.

**The files.** Clone the repository, and tell Azure once that you want to use Container Apps:

```bash
git clone https://github.com/kacytran1122/parts-desk.git && cd parts-desk
az provider register --namespace Microsoft.App --wait
az group create --name parts-desk --location eastus
```

## The public demo

Create it:

```bash
az deployment group create --resource-group parts-desk --template-file deploy/azure/demo.bicep \
  --parameters image=ghcr.io/kacytran1122/parts-desk@sha256:PASTE_IT_HERE \
  --query properties.outputs.address.value --output tsv
```

After a few minutes it prints the address of the demo. This command opens its pages, has three training photos read,
and checks that it refuses what is no photo or too large:

```bash
python3 scripts/check_demo.py https://ADDRESS_OF_YOUR_DEMO
```

The demo reads one photo at a time, and its visitors take turns. Each of them can send 30 photos a minute. Visitors
should only use the training photos or other made-up documents.

## The full app

### 1. Create a database

[Neon](https://neon.com) has a free plan that fits: it stores 1 GB and sends 5 GB a month, and the database sleeps while
nobody uses it and wakes up by itself.

1. Create a project with Postgres 17, the version that Parts Desk is tested with. Choose the region closest to the
   server. For Azure's `eastus`, that is `AWS US East (N. Virginia)`.
2. Click **Connect** and copy the address. It looks like
   `postgresql://user:password@ep-example-pooler.us-east-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require`.

The address contains the password, so treat it like one. Parts Desk creates its own tables, in a schema named
`parts_desk`, and leaves everything else in the database alone.

Supabase should work too, with the address of its **Session pooler** (its direct address needs IPv6, which this server
does not have). Its free projects are paused after about a week with little activity, and the server cannot start until
you restore the project by hand.

### 2. Create the server

Make an operator token. Inspectors sign in with it, so keep it in a password manager:

```bash
openssl rand -hex 24
```

Then create the server:

```bash
az deployment group create --resource-group parts-desk --template-file deploy/azure/main.bicep \
  --parameters image=ghcr.io/kacytran1122/parts-desk@sha256:PASTE_IT_HERE \
  --query properties.outputs.address.value --output tsv
```

The command asks for the operator token and for the address of the database. It does not show what you type, and
neither ends up in the history of your shell. After a few minutes it prints the address of your server.

Parts Desk can also estimate the rough size of a part, with the printed QR code beside it as a ruler. For that, measure
the QR code on your printed tags without its white border, and add the width in millimetres after the image, for example
`qrWidthMm=35`.

### 3. Check it

Run this command, paste the operator token and press Enter. Nothing appears while you paste:

```bash
read -rs PARTS_DESK_OPS_TOKEN && export PARTS_DESK_OPS_TOKEN
```

This then walks one training inspection through your server and checks every answer:

```bash
python3 scripts/check_deployment.py https://ADDRESS_OF_YOUR_SERVER
```

At the end it prints the number of that inspection. Come back after ten minutes, when the server has stopped, and run
the same command with the number added. It then checks that the inspection and its photos are still there.

## Later

| What | How |
| --- | --- |
| Update a server | Run `git pull`, then the command that created it, with the name of the newest image. |
| Change the token or the database | Run the command that created the full app again and enter the new one. |
| Watch the log | `az containerapp logs show --name parts-desk --resource-group parts-desk --follow` (nothing is stored, so open the address of the server first if it sleeps). For the demo, the name is `parts-desk-demo`. |
| Remove only the demo | `az containerapp delete --name parts-desk-demo --resource-group parts-desk` |
| Remove everything | `az group delete --name parts-desk` (this does not touch the database) |

Azure may choose [express](https://learn.microsoft.com/azure/container-apps/express-overview) for these servers, a newer
kind that starts faster and costs the same. Some pages of the portal do not work for it. It has its own at
[containerapps.azure.com](https://containerapps.azure.com).

The command for the full app always asks for both the token and the address, and it forgets `qrWidthMm` unless you add it
again. The old server keeps running, with the old token, until the new one is ready, and it stays if the new one does
not start. So check the server again as in step 3. When that works with a new token, the old one is no longer valid.

## What it costs

Azure gives every subscription 180,000 CPU seconds and 360,000 GB seconds a month for free
([details](https://learn.microsoft.com/azure/container-apps/billing)). For this size that is **50 hours a month**, for
the demo and the full app together. Every visit counts from the start of the server until about five minutes after the
last request. Anybody who opens the address starts the server, even without the token, and so do search engines.

After those 50 hours, an hour costs about $0.11 (East US and Japan East, December 2026). If something kept one server
awake for a whole month, that would be about $73. Azure never runs more than one copy of each, so neither can cost more
than that. A [budget](https://learn.microsoft.com/azure/cost-management-billing/costs/tutorial-acm-create-budgets) sends you
an email long before. It does not stop the server.

## When the database is full

The app then says that the database is full or takes no changes. Existing inspections can still be read. Photos take
most of the space: at 3 MB each, 1 GB holds about 300.

This removes every inspection that was not changed in the last 90 days, with its photos and its history. **There is no
way back**, so first export the reports that you want to keep. Run it in the SQL editor of your database host:

```sql
BEGIN READ WRITE;
DELETE FROM parts_desk.inspections WHERE updated_at < extract(epoch FROM now() - interval '90 days');
COMMIT;
```

Then run this by itself. New photos can now use the space, although your host may go on showing the same size:

```sql
VACUUM parts_desk.evidence;
```

If Supabase still takes no changes after that, follow
[its own guide](https://supabase.com/docs/guides/platform/database-size#read-only-mode).

## When it does not start

Watch the log while you open the address of the server. The last line says what is wrong.

| The log says | What to do |
| --- | --- |
| `PARTS_DESK_DATABASE_URL cannot be read` | The password contains a character such as `@` or `/`. Write `%40` for `@` and `%2F` for `/`. |
| `password authentication failed` or `failed to resolve host` | Copy the address from your database host again. |
| `cannot execute ... in a read-only transaction` | The host has locked the database, probably because it is full. A first start and some updates have to change the tables. Make room as described above. |
