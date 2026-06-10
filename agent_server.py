from fastapi import FastAPI, Request, HTTPException, BackgroundTasks
from fastapi.responses import JSONResponse
import hmac
import hashlib
import os
import json
import logging
import aiohttp
import base64
from dotenv import load_dotenv

load_dotenv()

# Force Ollama settings BEFORE any pr_agent usage
from pr_agent.config_loader import get_settings
settings = get_settings()
settings.config.git_provider = "azure"
settings.set("config.model", "ollama/deepseek-coder:6.7b")
settings.set("config.model_turbo", "ollama/deepseek-coder:6.7b")
settings.set("config.fallback_models", [])
settings.set("config.custom_model_max_tokens", 4096)
settings.set("litellm.drop_params", True)
settings.set("litellm.api_base", "http://ollama:11434")
settings.set("azure_devops.org", os.getenv("AZURE_DEVOPS_ORG"))
settings.set("azure_devops.pat", os.getenv("AZURE_DEVOPS_PAT"))

from pr_agent.agent.pr_agent import PRAgent

app = FastAPI(title="ADO PR Agent")
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "")
ADO_ORG = os.getenv("AZURE_DEVOPS_ORG")
ADO_PAT = os.getenv("AZURE_DEVOPS_PAT")


def get_auth_header():
    """Base64 encode PAT for ADO REST API."""
    credentials = base64.b64encode(f":{ADO_PAT}".encode()).decode()
    return {
        "Content-Type": "application/json",
        "Authorization": f"Basic {credentials}"
    }


def verify_webhook(payload: bytes, signature: str) -> bool:
    if not WEBHOOK_SECRET:
        return True
    mac = hmac.new(WEBHOOK_SECRET.encode(), msg=payload, digestmod=hashlib.sha256).hexdigest()
    return hmac.compare_digest(mac, signature)


def build_pr_url(payload: dict) -> str:
    resource = payload.get("resource", {})
    repo = resource.get("repository", {})
    org_url = ADO_ORG
    project = repo.get("project", {}).get("name", "")
    repo_name = repo.get("name", "")
    pr_id = resource.get("pullRequestId", "")
    return f"{org_url}/{project}/_git/{repo_name}/pullrequest/{pr_id}"


async def handle_pr_event(event_type: str, pr_url: str, pr_id: int, payload: dict):
    """Handle ADO PR webhook events."""
    try:
        agent = PRAgent()

        if event_type == "git.pullrequest.created":
            logger.info(f"New PR created: {pr_url}")
            logger.info("Running /describe...")
            await agent.handle_request(pr_url, "/describe")
            logger.info("Running /review...")
            await agent.handle_request(pr_url, "/review")
            logger.info("Running /improve...")
            await agent.handle_request(pr_url, "/improve")

        elif event_type == "git.pullrequest.updated":
            logger.info(f"PR updated: {pr_url}")
            await agent.handle_request(pr_url, "/review")

        elif event_type == "ms.vss-code.git-pullrequest-comment-event":
            resource = payload.get("resource", {})
            comment = resource.get("comment", {})
            comment_text = comment.get("content", "").strip()
            logger.info(f"Comment received: {comment_text}")
            if comment_text.startswith("/"):
                await agent.handle_request(pr_url, comment_text)

    except Exception as e:
        logger.error(f"Error handling PR event: {e}", exc_info=True)


@app.post("/webhook")
async def webhook(request: Request, background_tasks: BackgroundTasks):
    body = await request.body()
    signature = request.headers.get("x-hub-signature-256", "")
    if not verify_webhook(body, signature):
        raise HTTPException(status_code=401, detail="Invalid signature")

    payload = json.loads(body)
    event_type = payload.get("eventType", "")
    resource = payload.get("resource", {})
    pr_id = resource.get("pullRequestId")

    logger.info(f"Received event: {event_type}, PR: {pr_id}")

    supported_events = [
        "git.pullrequest.created",
        "git.pullrequest.updated",
        "ms.vss-code.git-pullrequest-comment-event"
    ]

    if event_type not in supported_events:
        return JSONResponse({"status": "ignored", "event": event_type})

    pr_url = build_pr_url(payload)
    background_tasks.add_task(handle_pr_event, event_type, pr_url, pr_id, payload)
    return JSONResponse({"status": "accepted", "pr_url": pr_url})


async def get_default_branch_commit(session, project, repo):
    """Get the latest commit SHA of the default branch."""
    url = f"{ADO_ORG}/{project}/_apis/git/repositories/{repo}/refs?filter=heads/main&api-version=7.1"
    async with session.get(url, headers=get_auth_header()) as resp:
        data = await resp.json()
        refs = data.get("value", [])
        # Try main first, then master
        for ref in refs:
            if ref["name"] in ["refs/heads/main", "refs/heads/master"]:
                return ref["objectId"], ref["name"].replace("refs/heads/", "")
        # fallback: return first ref
        if refs:
            return refs[0]["objectId"], refs[0]["name"].replace("refs/heads/", "")
        raise HTTPException(status_code=404, detail="No default branch found")


async def create_branch(session, project, repo, branch_name, from_commit):
    """Create a new branch from a commit SHA."""
    url = f"{ADO_ORG}/{project}/_apis/git/repositories/{repo}/refs?api-version=7.1"
    payload = [
        {
            "name": f"refs/heads/{branch_name}",
            "newObjectId": from_commit,
            "oldObjectId": "0000000000000000000000000000000000000000"
        }
    ]
    async with session.post(url, json=payload, headers=get_auth_header()) as resp:
        result = await resp.json()
        if resp.status not in [200, 201]:
            raise HTTPException(status_code=resp.status, detail=f"Branch creation failed: {result}")
        return result


async def commit_file(session, project, repo, branch_name, file_path, file_content, commit_message, from_commit):
    """Push a file commit to a branch."""
    url = f"{ADO_ORG}/{project}/_apis/git/repositories/{repo}/pushes?api-version=7.1"
    payload = {
        "refUpdates": [
            {
                "name": f"refs/heads/{branch_name}",
                "oldObjectId": from_commit
            }
        ],
        "commits": [
            {
                "comment": commit_message,
                "changes": [
                    {
                        "changeType": "add",
                        "item": {"path": f"/{file_path}"},
                        "newContent": {
                            "content": file_content,
                            "contentType": "rawtext"
                        }
                    }
                ]
            }
        ]
    }
    async with session.post(url, json=payload, headers=get_auth_header()) as resp:
        result = await resp.json()
        if resp.status not in [200, 201]:
            raise HTTPException(status_code=resp.status, detail=f"Commit failed: {result}")
        return result


async def create_pull_request(session, project, repo, source_branch, target_branch, title, description):
    """Create a pull request."""
    url = f"{ADO_ORG}/{project}/_apis/git/repositories/{repo}/pullrequests?api-version=7.1"
    payload = {
        "title": title,
        "description": description,
        "sourceRefName": f"refs/heads/{source_branch}",
        "targetRefName": f"refs/heads/{target_branch}",
        "isDraft": False
    }
    async with session.post(url, json=payload, headers=get_auth_header()) as resp:
        result = await resp.json()
        if resp.status not in [200, 201]:
            raise HTTPException(status_code=resp.status, detail=f"PR creation failed: {result}")
        return result


@app.post("/create-branch-and-pr")
async def create_branch_and_pr(request: Request):
    """
    Full workflow:
    1. Get latest commit from default branch
    2. Create new branch from it
    3. Commit a file to the new branch
    4. Open a Pull Request
    5. Webhook auto-triggers AI review

    Request body:
    {
        "project": "snowflake",
        "repo": "snowflake",
        "branch_name": "feature/my-feature",
        "file_path": "src/hello.py",
        "file_content": "print('hello world')",
        "commit_message": "Add hello.py",
        "pr_title": "Add hello world script",
        "pr_description": "This PR adds a simple hello world script"
    }
    """
    body = await request.json()

    required = ["project", "repo", "branch_name", "file_path", "file_content", "commit_message", "pr_title"]
    missing = [f for f in required if f not in body]
    if missing:
        raise HTTPException(status_code=400, detail=f"Missing fields: {missing}")

    project = body["project"]
    repo = body["repo"]
    branch_name = body["branch_name"]
    file_path = body["file_path"]
    file_content = body["file_content"]
    commit_message = body["commit_message"]
    pr_title = body["pr_title"]
    pr_description = body.get("pr_description", f"Auto-generated PR for branch {branch_name}")

    async with aiohttp.ClientSession() as session:

        # Step 1: Get latest commit from default branch
        logger.info("Step 1: Getting latest commit from default branch...")
        from_commit, default_branch = await get_default_branch_commit(session, project, repo)
        logger.info(f"Default branch: {default_branch}, commit: {from_commit}")

        # Step 2: Create branch
        logger.info(f"Step 2: Creating branch '{branch_name}'...")
        await create_branch(session, project, repo, branch_name, from_commit)
        logger.info(f"Branch '{branch_name}' created ✅")

        # Step 3: Commit file to branch
        logger.info(f"Step 3: Committing '{file_path}' to branch...")
        await commit_file(
            session, project, repo,
            branch_name, file_path, file_content,
            commit_message, from_commit
        )
        logger.info(f"File '{file_path}' committed ✅")

        # Step 4: Create PR
        logger.info("Step 4: Creating Pull Request...")
        pr = await create_pull_request(
            session, project, repo,
            branch_name, default_branch,
            pr_title, pr_description
        )
        pr_id = pr.get("pullRequestId")
        pr_url = f"{ADO_ORG}/{project}/_git/{repo}/pullrequest/{pr_id}"
        logger.info(f"PR #{pr_id} created ✅ → {pr_url}")

    return JSONResponse({
        "status": "success",
        "branch": branch_name,
        "pr_id": pr_id,
        "pr_url": pr_url,
        "message": f"Branch created, file committed, PR #{pr_id} opened. AI review triggered automatically via webhook."
    })


@app.post("/create-pr")
async def create_pr(request: Request):
    """Create a PR from an existing branch."""
    body = await request.json()
    required = ["project", "repo", "source_branch", "target_branch", "title"]
    missing = [f for f in required if f not in body]
    if missing:
        raise HTTPException(status_code=400, detail=f"Missing fields: {missing}")

    async with aiohttp.ClientSession() as session:
        pr = await create_pull_request(
            session,
            body["project"], body["repo"],
            body["source_branch"], body["target_branch"],
            body["title"], body.get("description", "Auto-generated PR")
        )
        pr_id = pr.get("pullRequestId")
        pr_url = f"{ADO_ORG}/{body['project']}/_git/{body['repo']}/pullrequest/{pr_id}"
        return JSONResponse({"status": "created", "pr_id": pr_id, "pr_url": pr_url})


@app.get("/health")
async def health():
    return {"status": "ok"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8080)