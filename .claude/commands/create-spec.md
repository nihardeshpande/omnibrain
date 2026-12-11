---
description: Create a detailed feature specification before implementation
argument-hint: "<feature_number> <feature_name>"
---

# Feature Specification Generator

## Pre-flight Checks (run first)

```bash
# 1. Check working directory is clean
if ! git diff --quiet || ! git diff --cached --quiet; then
    echo "Error: Working directory has uncommitted changes. Commit or stash first."
    exit 1
fi

# 2. Parse arguments: feature_slug = $2 (lowercase, kebab-case)
feature_slug=$(echo "$2" | tr '[:upper:]' '[:lower:]' | sed 's/[^a-z0-9]/-/g' | sed 's/--*/-/g' | sed 's/^-//' | sed 's/-$//')
branch_name="feature/$feature_slug"

# 3. Check if branch exists locally or remotely; if so, append -02, -03, etc.
counter=1
original_branch="$branch_name"
while git show-ref --verify --quiet "refs/heads/$branch_name" || git ls-remote --exit-code --heads origin "$branch_name" >/dev/null 2>&1; do
    counter=$((counter + 1))
    branch_name="${original_branch}-$(printf "%02d" $counter)"
done

# 4. Switch to main and pull latest
git checkout main 2>/dev/null || git checkout master 2>/dev/null
git pull origin $(git branch --show-current)

# 5. Create and switch to feature branch
git checkout -b "$branch_name"
echo "Created branch: $branch_name"
```

---

# Feature Specification Generator

Create a detailed, implementation-ready specification for the requested feature.

Arguments:
- `$1`: Feature number
- `$2`: Feature name

Example:
`/spec 3 expense-analytics`

## 1. Understand the Project

Before writing the specification, inspect the existing project:

- Read the project structure.
- Read relevant source files.
- Understand the current architecture.
- Identify existing features related to the requested functionality.
- Understand the database schema and models.
- Identify APIs, routes, services and UI components that may be affected.
- Review existing conventions and patterns.

Do not make assumptions about the project's architecture.

Use the Read tool to inspect files and Bash for permitted inspection commands when necessary.

## 2. Feature Analysis

Analyze the requested feature and identify:

- The core problem it solves.
- The user-facing functionality.
- User flows.
- Edge cases.
- Dependencies on existing features.
- Backend requirements.
- Frontend requirements.
- Database changes, if needed.
- API requirements.
- Security considerations.
- Validation and error handling.

Avoid unnecessary complexity. Follow existing architectural patterns.

## 3. Create the Specification

Create a specification file at:

`C:\OmniBrain\.claude\specs`

If the `specs/` directory does not exist, create it.

The specification must include:

### Feature Overview
- Feature number.
- Feature name.
- Purpose.
- Problem statement.
- Expected outcome.

### Scope
- Included functionality.
- Excluded functionality.
- Constraints.

### User Stories
Define realistic user stories with clear acceptance criteria.

### Functional Requirements
Number each requirement:

- FR-1
- FR-2
- FR-3

Each requirement must be testable and unambiguous.

### Non-Functional Requirements
Consider:

- Performance.
- Security.
- Reliability.
- Maintainability.
- Accessibility, where applicable.

### User Flow
Describe the complete flow from user interaction to the final outcome.

### UI/UX Requirements
If the feature has a frontend:

- Identify relevant screens.
- Define component behavior.
- Describe loading, empty, success and error states.
- Define responsive behavior.
- Follow existing design conventions.

### Backend Requirements
If the feature requires backend functionality:

- Define routes or endpoints.
- Define business logic.
- Define validation.
- Define authorization.
- Define error handling.

### Database Requirements
If database changes are required:

- Identify affected tables.
- Define new columns or tables.
- Define relationships.
- Define constraints and indexes.
- Define migration requirements.

Do not propose database changes unnecessarily.

### API Contract
For each required endpoint, specify:

- HTTP method.
- Endpoint.
- Authentication requirements.
- Request payload.
- Response structure.
- Error responses.

### Edge Cases
Identify possible failure scenarios and expected behavior.

### Security Considerations
Identify risks and mitigation measures, including authorization, input validation, data exposure and abuse prevention where relevant.

### Testing Requirements
Define:

- Unit tests.
- Integration tests.
- API tests.
- Frontend tests, where applicable.
- Edge case tests.

### Implementation Plan
Break implementation into small, logically ordered phases.

Each phase should be independently understandable and manageable.

### Acceptance Criteria
Create a checklist of measurable conditions that must be met before the feature is considered complete.

## 4. Specification Quality

The specification must:

- Be based on the actual codebase.
- Avoid inventing functionality unrelated to the requested feature.
- Reuse existing architecture.
- Be specific enough for an AI coding agent to implement without unnecessary clarification.
- Avoid vague requirements.
- Avoid overengineering.
- Consider backward compatibility.
- Clearly distinguish requirements from suggestions.

## 5. Output

Create the specification file only.

Do not implement the feature.
Do not modify source code.
Do not modify the database.
Do not create migrations.

After creating the file, print:

- The specification file path.
- A short summary of the feature.
- The major requirements identified.
- The implementation phases.

If the specification cannot be created, explain the reason.
