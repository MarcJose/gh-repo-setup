# SPDX-FileCopyrightText: 2026 Marc Jose <marc@hahn-jose.de>
# SPDX-License-Identifier: MIT
"""Creates a GitHub Project for a repository, or completes an existing one.

Existing columns, fields and views are never changed, only missing ones are added.
"""

from datetime import date, timedelta
from importlib import resources

from .config import Config, ProjectConfig
from .errors import GithubInitError
from .github import ApiError, GitHub
from .items import Item, ManualStep, load_catalog

FIND = """query($login: String!, $title: String!) {
  repositoryOwner(login: $login) { id ... on ProjectV2Owner {
    projectsV2(first: 100, query: $title) { nodes { id title closed url } } } } }"""
LINKED = """query($project: ID!, $after: String) { node(id: $project) { ... on ProjectV2 {
  repositories(first: 100, after: $after) { nodes { id } pageInfo { hasNextPage endCursor } } } } }"""
STATE = """query($project: ID!) { node(id: $project) { ... on ProjectV2 {
  fields(first: 100) { nodes { ... on ProjectV2FieldCommon { id name }
    ... on ProjectV2SingleSelectField { options { id name color description } } } }
  views(first: 100) { nodes { id name number } } } } }"""
WORKFLOWS = """query($project: ID!) { node(id: $project) { ... on ProjectV2 {
  workflows(first: 100) { nodes { name enabled } } } } }"""
CREATE = """mutation($owner: ID!, $repo: ID!, $title: String!) {
  createProjectV2(input: {ownerId: $owner, repositoryId: $repo, title: $title}) { projectV2 { id url } } }"""
DESCRIBE = """mutation($project: ID!, $description: String!, $readme: String!) {
  updateProjectV2(input: {projectId: $project, shortDescription: $description, readme: $readme, public: false}) {
    clientMutationId } }"""
LINK = """mutation($project: ID!, $repo: ID!) {
  linkProjectV2ToRepository(input: {projectId: $project, repositoryId: $repo}) { clientMutationId } }"""
SET_OPTIONS = """mutation($field: ID!, $options: [ProjectV2SingleSelectFieldOptionInput!]) {
  updateProjectV2Field(input: {fieldId: $field, singleSelectOptions: $options}) { clientMutationId } }"""
CREATE_FIELD = """mutation($project: ID!, $name: String!, $type: ProjectV2CustomFieldType!,
    $options: [ProjectV2SingleSelectFieldOptionInput!], $iteration: ProjectV2IterationFieldConfigurationInput) {
  createProjectV2Field(input: {projectId: $project, name: $name, dataType: $type,
    singleSelectOptions: $options, iterationConfiguration: $iteration}) { clientMutationId } }"""
CREATE_VIEW = """mutation($project: ID!, $name: String!, $layout: ProjectV2ViewLayout!) {
  createProjectV2View(input: {projectId: $project, name: $name, layout: $layout}) { projectV2View { id } } }"""
UPDATE_VIEW = """mutation($view: ID!, $name: String!, $layout: ProjectV2ViewLayout!, $filter: String,
    $configuration: ProjectV2ViewConfigurationInput) {
  updateProjectV2View(input: {viewId: $view, name: $name, layout: $layout, filter: $filter,
    configuration: $configuration}) { clientMutationId } }"""


def this_monday(today: date) -> date:
    """The start of the first iteration: with a later one, the board of the current sprint would be empty."""
    return today - timedelta(days=today.weekday())


def option_inputs(options: list) -> list[dict]:
    return [{"name": name, "color": color, "description": text} for name, color, text in options]


def merge_options(wanted: list[dict], existing: list[dict], keep_others: bool) -> list[dict]:
    """The new list of columns. Reused IDs keep the values of items and the automations."""
    by_name = {option["name"].lower(): option for option in existing}
    if not keep_others:
        ids = {name: {"id": option["id"]} for name, option in by_name.items()}
        return [ids.get(option["name"].lower(), {}) | option for option in wanted]
    return existing + [option for option in wanted if option["name"].lower() not in by_name]


class Board:
    def __init__(self, github: GitHub, config: Config, project: ProjectConfig, repo: dict):
        self.github, self.config, self.project = github, config, project
        self.repo_id = repo["node_id"]
        self.title = project.title or repo["name"]
        self.catalog = load_catalog("boards")
        if project.type not in self.catalog["boards"]:
            raise GithubInitError(
                f"Unknown project type '{project.type}', expected one of: {', '.join(self.catalog['boards'])}.")
        self.board = self.catalog["boards"][project.type]
        self.created = self.newly_linked = False
        self.new_views = set()
        owner = self.query(FIND, login=config.repository.split("/")[0], title=self.title)["repositoryOwner"]
        self.owner_id = owner["id"]
        found = next(
            (p for p in owner["projectsV2"]["nodes"] if p["title"] == self.title and not p["closed"]), {})
        self.id, self.url = found.get("id"), found.get("url")

    def query(self, query: str, **variables) -> dict:
        return self.github.graphql(query, variables)

    def state(self) -> tuple[dict, dict]:
        """Fields and views of the project by name."""
        if self.id is None:
            return {}, {}
        node = self.query(STATE, project=self.id)["node"]
        return tuple({entry["name"]: entry for entry in node[key]["nodes"] if entry} for key in ("fields", "views"))

    def is_linked(self) -> bool:
        after = None
        while True:
            page = self.query(LINKED, project=self.id, after=after)["node"]["repositories"]
            if any(repo["id"] == self.repo_id for repo in page["nodes"]):
                return True
            if not page["pageInfo"]["hasNextPage"]:
                return False
            after = page["pageInfo"]["endCursor"]

    def plan(self) -> list[Item]:
        fields, views = self.state()
        name = f"Project '{self.title}'"
        if self.id is None:
            items = [Item(name, f"create ({self.project.type}, private)", self.create)]
        elif self.is_linked():
            items = [Item(name)]
        else:
            self.newly_linked = True
            items = [Item(name, "link to the repository",
                          lambda: self.query(LINK, project=self.id, repo=self.repo_id))]

        def add(kind, name, missing, detail, action, *args):
            def apply():
                if self.id is None:
                    raise ApiError("the project was not created", None)
                action(*args)
            items.append(Item(f"Project {kind} '{name}'", detail if missing else "", apply if missing else None))

        columns = {option["name"].lower() for option in fields.get("Status", {}).get("options", [])}
        missing = [name for name, *_ in self.catalog["status"] if name.lower() not in columns]
        add("field", "Status", missing, f"add {', '.join(missing)}", self.set_columns)
        for name in self.board["fields"]:
            add("field", name, name not in fields, self.describe_field(name), self.create_field, name)
        self.new_views = {view["name"] for view in self.board["views"]} - views.keys()
        for view in self.board["views"]:
            detail = f"create {view['layout'].lower()}" + (f", filter {view['filter']}" if "filter" in view else "")
            add("view", view["name"], view["name"] not in views, detail, self.create_view, view)
        return items

    def create(self) -> None:
        answer = self.query(CREATE, owner=self.owner_id, repo=self.repo_id, title=self.title)
        project = answer["createProjectV2"]["projectV2"]
        self.id, self.url = project["id"], project["url"]
        self.created = True
        self.query(DESCRIBE, project=self.id, readme=self.readme(),
                   description=f"{self.project.type} board for {self.config.repository}")

    def readme(self) -> str:
        text = resources.files(__package__).joinpath("boards", self.board["readme"]).read_text(encoding="utf-8")
        owner, repo = self.config.repository.split("/")
        weeks = next((self.iterations(name)[0] for name in self.board["fields"]
                      if self.catalog["fields"][name]["type"] == "ITERATION"), 0)
        values = {"PROJECT_TITLE": self.title, "ORG": owner, "REPO": repo, "SPRINT_DAYS": str(weeks * 7)}
        for key, value in values.items():
            text = text.replace("{{" + key + "}}", value)
        return text

    def set_columns(self) -> None:
        status = self.state()[0]["Status"]
        options = merge_options(option_inputs(self.catalog["status"]), status["options"], not self.created)
        self.query(SET_OPTIONS, field=status["id"], options=options)

    def iterations(self, name: str) -> tuple[int, int, date]:
        field = self.catalog["fields"][name]
        return (self.project.weeks or field["weeks"], self.project.count or field["count"],
                self.project.start or this_monday(date.today()))

    def describe_field(self, name: str) -> str:
        if self.catalog["fields"][name]["type"] != "ITERATION":
            return "create"
        weeks, count, start = self.iterations(name)
        return (f"create {count} x {weeks} week(s) from {start}, "
                f"named '{name} 1' to '{name} {count}' (not calendar weeks)")

    def create_field(self, name: str) -> None:
        field = self.catalog["fields"][name]
        variables = {"project": self.id, "name": name, "type": field["type"]}
        if "options" in field:
            variables["options"] = option_inputs(field["options"])
        if field["type"] == "ITERATION":
            weeks, count, start = self.iterations(name)
            variables["iteration"] = {"startDate": start.isoformat(), "duration": weeks * 7, "iterations": [
                {"title": f"{name} {i + 1}", "startDate": (start + timedelta(weeks=weeks * i)).isoformat(),
                 "duration": weeks * 7}
                for i in range(count)
            ]}
        self.query(CREATE_FIELD, **variables)

    def manual_steps(self, planned: bool) -> list[ManualStep]:
        """What the API cannot set, with the names used in GitHub's documentation."""
        if self.id is None and not planned:
            return []  # creating the project failed
        steps = []
        later = "(link is shown once the project exists)"
        if self.needs_auto_add():
            steps.append(ManualStep(
                "Add new issues and pull requests to the project automatically",
                f"{self.url}/workflows" if self.url else later,
                ("In the list 'Default workflows', click 'Auto-add to project'",
                 "Click 'Edit' in the top right",
                 f"Under 'Filters', select the repository {self.config.repository} and enter: is:issue,pr is:open",
                 "Click 'Save and turn on workflow'",
                 "Issues that exist already are not added, add them by hand once"),
            ))
        iteration = next((name for name in self.board["fields"]
                          if self.catalog["fields"][name]["type"] == "ITERATION"), None)
        views = self.state()[1]
        for view in self.board["views"]:
            name = view["name"]
            if view["layout"] != "ROADMAP" or iteration is None or name not in self.new_views:
                continue
            if not planned and name not in views:
                continue
            steps.append(ManualStep(
                f"Set the dates of the view '{name}', which stays empty without them",
                f"{self.url}/views/{views[name]['number']}" if name in views else later,
                ("Click 'Date fields' in the top right",
                 f"Select '{iteration}' for both 'Start date' and 'Target date'"),
            ))
        return steps

    def needs_auto_add(self) -> bool:
        # Which repository a workflow covers is not readable, so ask again after linking another one.
        if self.id is None or self.newly_linked:
            return True
        workflows = self.query(WORKFLOWS, project=self.id)["node"]["workflows"]["nodes"]
        return not any(w["enabled"] and w["name"] == "Auto-add to project" for w in workflows)

    def create_view(self, view: dict) -> None:
        fields, views = self.state()
        layout = view["layout"] + "_LAYOUT"
        if self.created and "View 1" in views:
            view_id = views["View 1"]["id"]
        else:
            answer = self.query(CREATE_VIEW, project=self.id, name=view["name"], layout=layout)
            view_id = answer["createProjectV2View"]["projectV2View"]["id"]
        variables = {"view": view_id, "name": view["name"], "layout": layout, "filter": view.get("filter", "")}
        if view["layout"] != "ROADMAP":
            visible = [fields[name]["id"] for name in self.catalog["visible"] if name in fields]
            variables["configuration"] = {"visibleFieldIds": visible}
        self.query(UPDATE_VIEW, **variables)
