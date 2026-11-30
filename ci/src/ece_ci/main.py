from typing import Annotated

import dagger
from dagger import DefaultPath, Ignore, check, dag, function, object_type

SOURCE_FILTER = [
    "**",
    "!README.md",
    "!.gitignore",
    "!dagger.json",
    "!dagger.toml",
    "!analysis/",
    "!analysis/**",
    "!archive/",
    "!archive/**",
    "!docs/",
    "!docs/**",
    "!evaluations/",
    "!evaluations/**",
    "!fixtures/",
    "!fixtures/**",
    "!generators/",
    "!generators/**",
    "!infra/",
    "!infra/**",
    "!pipelines/",
    "!pipelines/**",
    "!scenarios/",
    "!scenarios/**",
    "!schemas/",
    "!schemas/**",
    "!scripts/",
    "!scripts/**",
    "!semantic/",
    "!semantic/**",
    "!tests/",
    "!tests/**",
    "docs/architecture/source/**/*.pptx",
    "**/.git",
    "**/.venv",
    "**/__pycache__",
    "**/.env",
    "**/.env.*",
    "**/.DS_Store",
    "ci/sdk",
]


@object_type
class EceCi:
    @function
    @check
    async def project(
        self,
        source: Annotated[dagger.Directory, DefaultPath("/"), Ignore(SOURCE_FILTER)],
    ) -> None:
        """Run scripts/check.sh (doc links + ECE JSON Schema contract suite)."""
        uv = dag.container().from_("ghcr.io/astral-sh/uv:0.13.7")
        await (
            dag.container()
            .from_("python:3.12-slim-bookworm")
            .with_exec(
                ["sh", "-c", "apt-get update && apt-get install -y --no-install-recommends git"]
            )
            .with_file("/usr/local/bin/uv", uv.file("/uv"))
            .with_workdir("/work")
            .with_directory("/work", source)
            .with_exec(["git", "init", "--initial-branch=main"])
            .with_exec(["git", "add", "--all"])
            .with_exec(["bash", "scripts/check.sh"])
            .sync()
        )
