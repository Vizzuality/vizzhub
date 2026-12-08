from app.modules.sbom.policy.dockerfile import RuntimeHit, final_base_image, image_subjects
from app.modules.sbom.policy.runtime_files import node_version_from, python_version_from

MULTI = """# syntax=docker/dockerfile:1
ARG NODE_IMAGE=node:22-alpine
FROM --platform=$BUILDPLATFORM ${NODE_IMAGE} AS deps
RUN npm ci
FROM deps AS builder
RUN npm run build
FROM nginx:1.27-alpine as runner
COPY --from=builder /app/dist /usr/share/nginx/html
"""


def test_last_stage_is_final():
    assert final_base_image(MULTI) == "nginx:1.27-alpine"


def test_target_resolves_arg_and_is_case_insensitive():
    assert final_base_image(MULTI, "builder") == "node:22-alpine"
    assert final_base_image(MULTI, "Deps") == "node:22-alpine"


def test_stage_chain():
    assert final_base_image("FROM node:22-alpine AS deps\nFROM deps AS runner\n") == (
        "node:22-alpine"
    )


def test_scratch_missing_default_and_unknown_target_are_none():
    assert final_base_image("FROM python:3.13-slim\nFROM scratch\n") is None
    assert final_base_image("ARG BASE\nFROM $BASE\n") is None
    assert final_base_image(MULTI, "nope") is None


def test_multistage_final_stage_follows_reference():
    df = "ARG NODE=20\nFROM node:${NODE}-alpine3.19 AS base\nFROM base AS runner\n"
    assert final_base_image(df) == "node:20-alpine3.19"


def test_unresolved_arg_and_scratch_are_none():
    assert final_base_image("FROM ${BASE}\n") is None
    assert final_base_image("FROM golang:1.22 AS b\nFROM scratch\n") is None
    assert final_base_image("") is None
    assert final_base_image("# only a comment\n") is None


def test_platform_flag_skipped():
    df = "FROM --platform=linux/amd64 python:3.12-slim-bookworm\n"
    assert final_base_image(df) == "python:3.12-slim-bookworm"


def test_arg_after_first_from_is_ignored_and_quotes_stripped():
    assert final_base_image('ARG V="3.12"\nFROM python:${V}\n') == "python:3.12"
    assert final_base_image("FROM python:3.12\nARG V=3.9\n") == "python:3.12"
    assert final_base_image("FROM $V\n", None) is None


def test_stage_cycle_is_bounded():
    assert final_base_image("FROM a AS b\nFROM b AS a\n") is None


def test_image_subjects():
    assert image_subjects("node:20-alpine3.19") == [
        RuntimeHit("node", "20"),
        RuntimeHit("alpine", "3.19"),
    ]
    assert image_subjects("python:3.12-slim-bookworm@sha256:abc") == [
        RuntimeHit("python", "3.12"),
        RuntimeHit("debian", "12"),
    ]
    assert image_subjects("docker.io/library/debian:bullseye") == [RuntimeHit("debian", "11")]
    assert image_subjects("ghcr.io/acme/app:1.0") == []
    assert image_subjects("node:latest") == []
    assert image_subjects("node") == []


def test_image_subjects_distros_and_slim():
    assert image_subjects("ubuntu:22.04") == [RuntimeHit("ubuntu", "22.04")]
    assert image_subjects("ubuntu:noble") == [RuntimeHit("ubuntu", "24.04")]
    assert image_subjects("alpine:3.19.1") == [RuntimeHit("alpine", "3.19.1")]
    assert image_subjects("debian:12-slim") == [RuntimeHit("debian", "12")]
    assert image_subjects("node:20-slim") == [RuntimeHit("node", "20")]
    assert image_subjects("python:3.11-jammy") == [
        RuntimeHit("python", "3.11"),
        RuntimeHit("ubuntu", "22.04"),
    ]


def test_node_and_python_versions():
    assert node_version_from("v20.11.0\n", None) == "20.11.0"
    assert node_version_from("lts/*", '{"engines":{"node":">=18"}}') is None
    assert node_version_from(None, '{"engines":{"node":"18 || 20"}}') == "18"
    assert node_version_from(None, '{"engines":{"node":">=18"}}') == "18"
    assert node_version_from(None, '{"engines":{"node":"^20.9.0"}}') == "20.9.0"
    assert node_version_from(None, "not json") is None
    assert node_version_from(None, '{"name":"x"}') is None
    assert node_version_from(None, None) is None
    assert python_version_from("3.12.1\n", None, None) == "3.12.1"
    assert python_version_from(None, '[project]\nrequires-python = ">=3.11"\n', None) == "3.11"
    assert python_version_from(None, '[project]\nrequires-python = "~=3.10"\n', None) == "3.10"
    assert python_version_from(None, None, "python-3.9.18") == "3.9.18"
    assert python_version_from(None, "not toml [[[", None) is None
    assert python_version_from(None, None, None) is None


def test_not_equal_clauses_are_skipped():
    pyproject = '[project]\nrequires-python = "!=3.9.*,>=3.8"\n'
    assert python_version_from(None, pyproject, None) == "3.8"
    assert node_version_from(None, '{"engines":{"node":"!=21, >=20"}}') == "20"


def test_arg_substitution_matches_whole_names():
    df = "ARG NODE=20\nARG NODE_IMAGE=node:22-alpine\nFROM $NODE_IMAGE\n"
    assert final_base_image(df) == "node:22-alpine"
    df = "ARG NODE=20\nFROM ${NODE_IMAGE}\n"
    assert final_base_image(df) is None
    df = "ARG NODE=20\nFROM $NODE_IMAGE\n"
    assert final_base_image(df) is None


def test_arg_values_referencing_other_args_resolve():
    df = "ARG BASE=node:${V}-alpine\nARG V=20\nFROM ${BASE}\n"
    assert final_base_image(df) == "node:20-alpine"
