# Embedding Claude Code in Your Own Web Application with the Claude Agent SDK

What if I could ask Claude Code for a change and try it out in the same browser tab?

I built a web playground with a chat on the left and a running application on the right. When I open a workspace, Docker starts a copy of a small task tracker. I can ask Claude to change it in the chat. The Claude Agent SDK for Python runs inside that workspace, uses Amazon Bedrock for inference and gives Claude tools to edit the source files and run the build. The preview updates as the files change. I can click around in the result, then switch to **Git Diff** to see what I’d be committing.

![Gonzalo reviews a Git diff while a tiny Claude Code agent works inside a Docker container.](docs/images/claude-code-workshop.png)

For the demo I picked a checkbox. My tracker has three tasks, one of them finished. When I plan my morning, I want to see the two I still have to do. Ten minutes later, sharing my screen at stand-up, I want the third one back. So when I ask Claude to add a “Show completed” checkbox, who decides whether it starts checked?

Here’s the prompt I used for the demo.

> Add a “Show completed” checkbox to the task tracker. Before editing, use AskUserQuestion to ask whether completed tasks should be visible or hidden by default. Keep the two counters as totals. Make the change in React and run the frontend build.

https://github.com/user-attachments/assets/a68ce202-a289-47c4-8414-0a901342bed1

![The playground waiting for an answer about the checkbox default. The original task tracker still shows two pending tasks and one completed task.](docs/images/filter-question.png)

I selected **Hidden by default**. At that point the preview still showed all three tasks. Clicking **Continue** answered a tool call that was already running inside the container. That round trip was the part I wanted to get right.

## What stays alive while I decide?

The playground has two FastAPI processes with different lifetimes. The one behind the UI creates workspaces through the Docker API. The one inside each container looks after that workspace’s application and its Claude session. The worker commits the initial files to Git, starts the services described in `.workspace.yaml` and connects a `ClaudeSDKClient` with its working directory set to the application. In this example the services are a FastAPI task API and a Vite dev server for the React frontend. [Workspace definition](examples/task-tracker/.workspace.yaml)

Bedrock handles model inference. The SDK runs the tool loop inside the container, so an edit lands on the same filesystem that Vite watches. For the Bedrock path I set `CLAUDE_CODE_USE_BEDROCK=1` and give the workspace AWS credentials. An optional Compose integration resolves an AWS profile in the manager and passes temporary credentials to the worker when it creates the workspace. [Provider configuration](playground/README.md#credentials)

The worker keeps the SDK client connected across prompts. Sending a prompt starts a background task whose main loop fits in three lines.

```python
await self._client.query(prompt)
async for message in self._client.receive_response():
    await self._handle(message, run_id)
```

That client owns the conversation. The browser can disconnect while the worker is waiting for me. A follow-up prompt in the same workspace can refer to the previous change because it goes to the same client. Destroying the workspace discards the session and its working copy. [Worker implementation](sandbox/worker/agent.py) · [Claude Agent SDK for Python](https://github.com/anthropics/claude-agent-sdk-python)

## Answering a tool call from React

For this run, Claude supplied the question, the two option labels and their descriptions through `AskUserQuestion`. The SDK passes that input to the worker’s `can_use_tool` callback. The worker creates an `asyncio.Future` for the pending answer, gives it a question ID and emits a `question_required` event. React has everything it needs to render the form in the screenshot.

```mermaid
sequenceDiagram
    actor B as Browser
    participant P as Playground API
    participant W as Workspace worker
    participant S as Claude Agent SDK
    B->>P: Submit prompt
    P->>W: Start run
    W->>S: query(prompt)
    S->>W: AskUserQuestion callback
    W-->>P: question_required (SSE)
    P-->>B: Stream question and options
    Note over W: Callback awaits the answer
    B->>P: POST answer with question ID
    P->>W: Forward selection
    W->>W: Validate answer and resolve Future
    W-->>S: Return questions and answers
    S-->>W: Continue the same run
```

The two directions use different transports. Server-sent events (SSE) carry questions, tool activity and completion notices to the browser. The answer travels back in an ordinary HTTP POST. The worker checks that the choice belongs to the question and resolves the future. On the successful path the callback returns the original questions along with the selected labels.

```python
return PermissionResultAllow(
    updated_input={"questions": input_data.get("questions", []), "answers": answers}
)
```

There’s no second `query()` here. In the demo’s event stream, `agent_started`, `question_required`, `question_answered` and `agent_completed` all carried the same run ID. The question ID tells the worker which future to resolve. The run ID lets us trace the work on both sides of that pause. [Question registry](sandbox/worker/questions.py)

One practical detail is what happens if I reload the tab with the form open. The worker keeps the last 2,000 numbered events in memory. A fresh page can rebuild the pending form from that history, and an interrupted stream can reconnect from its last event ID. The question itself still lives in the worker. By default I have ten minutes to answer before the callback denies the request. [Event buffer](sandbox/worker/events.py) · [SSE relay](playground/backend/app/relay.py)

## Trying the change while the code is still in the workspace

The preview is the app’s own Vite server, embedded in an iframe on a separate port. The gateway forwards Vite’s WebSocket as well as HTTP. When Claude edits the React component inside the container, Vite sees the file change and pushes the update to the preview. The chat has no role in rendering the task list.

![The live preview with Show completed unchecked. Two tasks are visible and the counters still read Pending 2 and Completed 1.](docs/images/filter-preview.png)

The tracker opened on the two tasks I still had to do. I used Playwright to check the box. **Read the project README** came back. I unchecked it and the row disappeared again. The **Completed** counter still showed **1**. The build had succeeded and all 13 backend tests had passed. Trying the checkbox in the browser told me something those tests didn’t cover. The finished task was still there when I wanted it back.

Then I opened **Git Diff**. The worker compares the working tree against the commit it made when the workspace started. It marks new files with Git’s intent-to-add flag so they also appear in the patch. Keeping that baseline fixed means a second prompt can refine the implementation and I can still review the whole change. [Git diff implementation](sandbox/worker/git_diff.py)

![Git Diff showing the new showCompleted state and visibleTasks filter in App.tsx, alongside a change to TypeScript build metadata.](docs/images/filter-diff.png)

The diff explains the counter. React still calculates `completed` from all the tasks. Only the list uses `visibleTasks`. It also shows a second changed file I hadn’t asked for. Running the build updated `frontend/tsconfig.tsbuildinfo` in the workspace. I’d leave that generated change out of a feature commit. It’s exactly the sort of thing a working preview won’t tell you.

## Where I’d run this

I use this as a local, single-user experiment. Each workspace has its own files, processes and resource limits. The manager has access to the Docker socket, the playground API has no user authentication, and the agent’s shell can read the provider credentials available to the worker. On Docker Desktop a workspace can also reach services published on the host. A shared deployment would need per-user access control, stronger isolation and a way to invoke the model without handing its credentials to the code being edited. [Setup and engineering notes](docs/engineering-notes.md)

Where would I use this beyond a task tracker? The next time a colleague sends me a screenshot of our orders page with a column circled and asks, “Could we group these by customer?” I’d like to open a working copy, put that question in the chat and try the result together. They might click the first group and say, “Yes, like that. Can we put the newest order first?”

That second request is why I wanted the preview beside the chat. We’d both be looking at the same orders, they could tell me exactly what felt wrong, and I’d already have a diff to review.
