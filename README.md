# AI PR Agent for Azure DevOps

An intelligent FastAPI-based webhook server that automatically reviews, describes, and improves pull requests in Azure DevOps using the PR Agent framework with Ollama local models.

## Overview

This agent listens for Azure DevOps webhook events and automatically performs AI-powered code reviews on pull requests using a local Ollama model. It supports multiple commands and workflows:

- **Automatic Reviews**: Triggered on PR creation and updates
- **PR Descriptions**: Auto-generates detailed PR descriptions
- **Code Improvement Suggestions**: Provides enhancement recommendations
- **Comment-Based Commands**: Responds to `/` commands in PR comments
- **Branch & PR Creation**: Programmatically create branches and pull requests

## Features

- 🤖 **AI-Powered Code Review** - Uses local Ollama models (Deepseek Coder) for privacy
- 🔐 **Webhook Security** - HMAC SHA-256 signature verification
- 📝 **Multi-Command Support** - `/describe`, `/review`, `/improve` and custom commands
- 🔄 **Azure DevOps Integration** - Full REST API support for branches, commits, and PRs
- 🚀 **Async Processing** - Non-blocking background task handling
- 📊 **Comprehensive Logging** - Detailed operation tracking

## Prerequisites

- Python 3.10+
- Azure DevOps organization and project
- Ollama running locally (port 11434)
- ngrok for webhook exposure (optional, for local testing)

## Environment Setup

Create a `.env` file with the following variables:

```bash
# Azure DevOps Configuration
AZURE_DEVOPS_ORG=https://dev.azure.com/your-organization
AZURE_DEVOPS_PAT=your-personal-access-token

# Webhook Security (optional)
WEBHOOK_SECRET=your-webhook-secret

# ngrok for local testing (optional)
NGROK_AUTHTOKEN=your-ngrok-token
```

### Getting Azure DevOps Credentials

1. **Organization URL**: `https://dev.azure.com/{your-organization}`
2. **Personal Access Token (PAT)**:
   - Go to Azure DevOps → User settings → Personal access tokens
   - Create a new token with scopes: `Code (read)`, `Code (write)`
   - Copy and store in `.env`

## Installation

1. Clone the repository:
```bash
git clone <repo-url>
cd ai_pr_agent-
```

2. Install dependencies:
```bash
pip install -r requirements.txt
```

3. Set up environment variables:
```bash
cp .env.example .env
# Edit .env with your Azure DevOps credentials
```

## Running the Server

### Local Development
```bash
python agent_server.py
```

The server starts on `http://localhost:8080`

### With Docker (if Dockerfile exists)
```bash
docker build -t ai-pr-agent .
docker run -p 8080:8080 --env-file .env ai-pr-agent
```

## API Endpoints

### `/webhook` (POST)
Receives Azure DevOps webhook events. The server automatically handles:
- `git.pullrequest.created` - Triggers `/describe`, `/review`, `/improve`
- `git.pullrequest.updated` - Triggers `/review`
- `ms.vss-code.git-pullrequest-comment-event` - Processes command comments

**Request Headers:**
- `x-hub-signature-256`: HMAC SHA-256 signature for security verification

### `/create-branch-and-pr` (POST)
Full workflow to create a branch, commit a file, and open a PR.

**Request Body:**
```json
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
```

### `/create-pr` (POST)
Create a PR from an existing branch.

**Request Body:**
```json
{
  "project": "snowflake",
  "repo": "snowflake",
  "source_branch": "feature/my-feature",
  "target_branch": "main",
  "title": "My Feature PR",
  "description": "Detailed description (optional)"
}
```

### `/health` (GET)
Health check endpoint.

**Response:**
```json
{
  "status": "ok"
}
```

## Configuration

The agent is configured to use:
- **Model**: `ollama/deepseek-coder:6.7b`
- **Max Tokens**: 4096
- **Git Provider**: Azure DevOps
- **Fallback Models**: None (uses primary model only)

To modify settings, edit the configuration section in `agent_server.py` (lines 14-22).

## Webhook Setup in Azure DevOps

1. Go to your project settings → Service hooks → Create subscription
2. Choose event type: **Pull request created** or **Pull request updated**
3. Set webhook URL: `https://your-server/webhook`
4. Add security token to header: `x-hub-signature-256`
5. Test the connection

## How It Works

### Webhook Flow
```
1. Azure DevOps sends webhook event
2. Server verifies HMAC signature
3. Background task processes event
4. PR Agent runs AI analysis
5. Comments/suggestions posted to PR
```

### Branch & PR Creation Flow
```
1. GET latest commit from default branch
2. CREATE new branch from that commit
3. COMMIT file to new branch
4. CREATE pull request
5. Webhook auto-triggers AI review
```

## Troubleshooting

### Connection Issues
- Verify Ollama is running: `curl http://ollama:11434/api/tags`
- Check network: `curl https://dev.azure.com/`
- Verify credentials in `.env`

### Webhook Not Triggering
- Check HMAC signature verification
- Verify webhook URL is accessible
- Review Azure DevOps service hooks logs

### Model Issues
- Pull Deepseek Coder: `ollama pull deepseek-coder:6.7b`
- Check Ollama logs: `docker logs ollama` (if using Docker)

## Development

### Project Structure
```
ai_pr_agent-/
├── agent_server.py          # Main FastAPI application
├── .env                     # Environment variables
├── .env.example             # Example environment file
└── requirements.txt         # Python dependencies
```

### Logging
Logs are printed to stdout with INFO level. Set environment variable to change:
```python
logging.basicConfig(level=logging.DEBUG)
```

## Dependencies

Key packages:
- `fastapi` - Web framework
- `aiohttp` - Async HTTP client
- `python-dotenv` - Environment variable management
- `pr-agent` - AI code review engine
- `litellm` - LLM wrapper for Ollama
- `uvicorn` - ASGI server

See `requirements.txt` for full list.

## Security Considerations

- **Webhook Verification**: HMAC SHA-256 signatures prevent unauthorized requests
- **Credentials**: Store PAT and secrets in `.env`, never commit to git
- **Rate Limiting**: Consider implementing rate limits for production
- **Local Models**: Using Ollama keeps code review data private

## Contributing

1. Create a feature branch
2. Make your changes
3. Test thoroughly
4. Submit a pull request

## License

[Add your license here]

## Support

For issues or questions:
- Check the troubleshooting section
- Review Azure DevOps webhook logs
- Check application logs for detailed error messages

## Future Enhancements

- [ ] Rate limiting and throttling
- [ ] PR review history tracking
- [ ] Custom command plugins
- [ ] Multiple model support
- [ ] Metrics and analytics dashboard
