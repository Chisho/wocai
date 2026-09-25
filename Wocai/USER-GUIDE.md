# Wocai — User Guide

This guide tells you what you need to use Wocai, and how to find your
projects. The design spec is `Wocai/SPEC.md`.

## What you need

- **Docker** (Docker Desktop on Windows and macOS).
- **VS Code** and its **Dev Containers** extension
  (`ms-vscode-remote.remote-containers`), on the **same machine** as your
  browser and Docker. The "Open in VS Code" buttons use them.

## Start Wocai

```
docker compose up -d
```

Open http://localhost:8700. With no model configured, the setup screen
opens: add one model, test the connection, choose the Assistant's model,
create the first project.

## Where your projects are

Your projects are **inside Docker**, in the volume `wocai-projects`. They
are not in a folder on your disk. To see them:

- Press **Open in VS Code** on a project, an agent, a stage, a file or a
  run. VS Code opens that item inside the container `wocai`.
- In Docker Desktop, open **Volumes → wocai-projects**.

**Do not run `docker compose down -v`, and do not delete the volume
`wocai-projects`:** that removes all your projects. Make a backup first
(below).

### The first time you open a link

VS Code asks for permission to open a remote file. Select **Allow**. To
stop this question, set `security.promptForRemoteFileProtocolHandling` to
`false` in the VS Code settings.

The first attach also installs the VS Code server in the container. This
takes about one minute. The server stays in the volume `wocai-home`.

### When the button does nothing

- Make sure that VS Code and the Dev Containers extension are installed.
- Make sure that the container runs: `docker ps` shows `wocai`.
- If you changed the container name in `docker-compose.yml`, change
  `WOCAI_CONTAINER_NAME` to the same name.
- A disabled button with the hint "needs the app to run in Docker" means
  that the app does not run in Docker.
- Known limit: a folder or a file whose name ends with a colon and a
  number (for example `data:2` or `log:3`) does not open correctly: VS
  Code reads the number as a line. Rename it.

## Back up and move projects

Run the commands below in PowerShell or in a POSIX shell (bash, zsh).
cmd.exe does not know `${PWD}`.

Copy one project out of the container:

```
docker cp wocai:/data/projects/<project> ./<project>
```

Back up all projects into one file:

```
docker run --rm -v wocai-projects:/data:ro -v "${PWD}:/backup" alpine tar czf /backup/wocai-projects.tgz -C /data .
```

Restore that file into the volume (as uid 1000, the app's user). Run
`docker compose up -d` one time before, so that the volume exists and
belongs to that user, then `docker compose stop` until the restore is
done:

```
docker run --rm -u 1000:1000 -v wocai-projects:/data -v "${PWD}:/backup" alpine tar xzf /backup/wocai-projects.tgz -C /data
docker compose start
```

## Move an old `./projects` folder into the volume

Before this version, projects were in a `./projects` folder next to
`docker-compose.yml`. To move them:

```
docker compose up -d
docker compose stop
docker run --rm -u 1000:1000 -v wocai-projects:/data -v "${PWD}/projects:/src:ro" alpine sh -c "cp -R /src/. /data/"
docker compose start
```

The first command makes the volume and gives it to the app's user
(uid 1000). Stop the app before the copy: the file watcher must not see
a project that is only partly copied. Then make sure that the projects
show in the picker, and delete the old folder.

## Models and keys

Keys stay in `./config` on your disk. They never go into a project. You can
give a key inline in Settings, or put it in a file in `./config` and name
that file (`api_key_file`).

Note for z.ai: a GLM Coding Plan key works only on
`https://api.z.ai/api/coding/paas/v4`.
