"""Every GraphQL document the server and the connector send to Linear (R19).

They're kept here so the tests can check each against Linear's schema (``tests/api``): a field,
argument or type Linear doesn't have fails them offline. Variables carry every value the
requester or the model gives; nothing is pasted into a document.
"""

from __future__ import annotations

_SUMMARY = """
  id identifier url title updatedAt priorityLabel
  state { id name type }
  team { id key visibility }
  assignee { id name email }
"""
SUMMARY = "fragment Summary on Issue {" + _SUMMARY + "}"
SEARCH_SUMMARY = "fragment SearchSummary on IssueSearchResult {" + _SUMMARY + "}"

# A person, by the email their account here was found by (D38): whether they may sign in, what
# Linear lets them see, and the teams they're in. Disabled accounts too, to say why not.
PERSON = """
query Person($email: String!) {
  users(filter: {email: {eqIgnoreCase: $email}}, includeDisabled: true, first: 2) {
    nodes { id email active app guest canAccessAnyPublicTeam teams(first: 250) { nodes { id } } }
  }
}"""

# Whoever the token acts as: an app, for the bootstrap's checks.
VIEWER = "query Viewer { viewer { id name displayName app } }"

TEAM = """
query Team($key: String!) {
  teams(filter: {key: {eqIgnoreCase: $key}}, first: 2) { nodes { id key name visibility } }
}"""

ISSUE_TEAM = """
query IssueTeam($id: String!) {
  issue(id: $id) { id identifier url team { id key visibility } }
}"""

# R19b: each document's complexity stays under Linear's 10,000-point limit for one query
# (developers/rate-limiting); ISSUE, with its comments and relations, is the largest.
ISSUE = (
    """
query Issue($id: String!) {
  issue(id: $id) {
    ...Summary
    description createdAt
    creator { name }
    comments(first: 100) { nodes { body createdAt user { name } botActor { name } } }
    relations(first: 50) {
      nodes { type relatedIssue { identifier url team { id visibility } } }
    }
    inverseRelations(first: 50) {
      nodes { type issue { identifier url team { id visibility } } }
    }
  }
}"""
    + SUMMARY
)

SEARCH = (
    """
query Search($term: String!, $filter: IssueFilter, $first: Int) {
  searchIssues(term: $term, filter: $filter, first: $first, includeComments: true) {
    nodes { ...SearchSummary }
  }
}"""
    + SEARCH_SUMMARY
)

LIST = (
    """
query List($filter: IssueFilter, $first: Int) {
  issues(filter: $filter, first: $first, orderBy: updatedAt) { nodes { ...Summary } }
}"""
    + SUMMARY
)

# A team's statuses, inherited ones included (a sub-team may use its parent's). R19b: from
# Team.states' schema description.
STATES = """
query States($team: String!) {
  team(id: $team) { states(first: 100) { nodes { id name type position } } }
}"""

# The relations an issue has, both ways, so a link never replaces another.
LINKS = """
query Links($id: String!) {
  issue(id: $id) {
    relations(first: 50) { nodes { type relatedIssue { id } } }
    inverseRelations(first: 50) { nodes { type issue { id } } }
  }
}"""

# Someone to assign, by their email or their name in Linear.
ASSIGNEE = """
query Assignee($name: String!) {
  users(
    filter: {
      or: [{email: {eqIgnoreCase: $name}}, {displayName: {eqIgnoreCase: $name}}]
      active: {eq: true}
      app: {eq: false}
    }
    first: 2
  ) { nodes { id } }
}"""

CREATE = (
    """
mutation Create($input: IssueCreateInput!) {
  issueCreate(input: $input) { success issue { ...Summary } }
}"""
    + SUMMARY
)

COMMENT = """
mutation Comment($input: CommentCreateInput!) {
  commentCreate(input: $input) { success comment { id } }
}"""

RELATE = """
mutation Relate($input: IssueRelationCreateInput!) {
  issueRelationCreate(input: $input) { success issueRelation { id type } }
}"""

UPDATE = (
    """
mutation Update($id: String!, $input: IssueUpdateInput!) {
  issueUpdate(id: $id, input: $input) { success issue { ...Summary description priority } }
}"""
    + SUMMARY
)

ALL = {
    name: value
    for name, value in dict(globals()).items()
    if name.isupper()
    and not name.startswith("_")
    and name not in {"SUMMARY", "SEARCH_SUMMARY"}
    and isinstance(value, str)
}
