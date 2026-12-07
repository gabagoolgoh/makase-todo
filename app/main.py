"""makase-todo: one page of to-dos, served by FastAPI and held in memory."""

from __future__ import annotations

import html
from dataclasses import dataclass
from typing import Annotated

from fastapi import FastAPI, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse

app = FastAPI(title="makase-todo")


@dataclass
class Todo:
    """One to-do. The *Done* button beside it sets ``done``."""

    id: int
    title: str
    done: bool = False


STARTERS = (
    ("Buy milk", True),
    ("Water the plants", False),
    ("Call the dentist", False),
    ("Read a chapter of a book", False),
    ("Take out the recycling", False),
)
"""The to-dos the page opens with, as ``(title, done)``, so a fresh start shows a populated
list with one already done."""

todos: list[Todo] = []
"""Every to-do, in the order added. Nothing survives a restart."""


def reset() -> None:
    """Put the list back to the starters. Runs at import, and before each test."""
    todos.clear()
    for title, done in STARTERS:
        add(title).done = done


def add(title: str) -> Todo:
    """Append a to-do with the next free id."""
    todo = Todo(id=max((one.id for one in todos), default=0) + 1, title=title)
    todos.append(todo)
    return todo


def remaining() -> str:
    """How many to-dos are not done yet, as a line for the page."""
    left = sum(1 for todo in todos if not todo.done)
    if left == 0:
        return "Nothing left"
    return f"{left} left"


def item(todo: Todo, editing_id: int | None = None) -> str:
    """One to-do's list item: its escaped title as a clickable line that toggles done,
    struck through once it is done, with *Edit* and a cross icon delete button beside it,
    or, when ``editing_id`` is its id, an inline form with *Save* and *Cancel* for changing
    the title. The delete form is a sibling of the toggle form, never inside it, so clicking
    the cross icon cannot also toggle the item."""
    title = html.escape(todo.title)
    delete = (
        f'<form class="delete" method="post" action="/todos/{todo.id}/delete">'
        f'<button class="del-btn" type="submit" aria-label="Delete {title}">'
        '<svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor"'
        ' stroke-width="2" stroke-linecap="round" aria-hidden="true">'
        '<path d="M4 4l8 8M12 4l-8 8"/></svg>'
        "</button></form>"
    )
    if todo.id == editing_id:
        return (
            f'      <li class="todo editing">'
            f'<form class="edit" method="post" action="/todos/{todo.id}/title">'
            f'<input name="title" value="{html.escape(todo.title)}" aria-label="Title">'
            '<button type="submit">Save</button>'
            '<a href="/">Cancel</a>'
            f"</form> {delete}</li>"
        )
    label = f"<s>{title}</s>" if todo.done else title
    state = " done" if todo.done else ""
    edit = f'<a class="edit" href="/?edit={todo.id}">Edit</a>'
    return (
        f'      <li class="todo{state}">'
        f'<form class="toggle" method="post" action="/todos/{todo.id}/toggle">'
        f'<button class="line" type="submit">{label}</button>'
        f"</form> {edit} {delete}</li>"
    )


def render(editing_id: int | None = None) -> str:
    """The whole page, as one HTML string, with the to-do whose id is ``editing_id`` open
    for inline editing."""
    items = "\n".join(item(todo, editing_id) for todo in todos)
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>To-dos</title>
  <style>
    body {{
      font-family: system-ui, sans-serif;
      font-size: 13px;
      line-height: 1.35;
      background: #ffffff;
      color: #111111;
      margin: 0;
      padding: 8px 14px;
    }}
    main {{ max-width: 32rem; }}
    h1 {{ font-size: 17px; margin: 0 0 2px; }}
    p.remaining {{ margin: 0 0 6px; font-size: 12px; color: #555555; }}
    ul {{ margin: 0 0 8px; padding-left: 1.2rem; }}
    li.todo {{ margin: 0.35rem 0; display: flex; align-items: center; gap: 0.45rem; }}
    form.toggle {{ display: inline; }}
    form.delete {{ display: inline-flex; }}
    button.del-btn {{
      background: transparent;
      border: 1px solid transparent;
      border-radius: 4px;
      color: #777777;
      cursor: pointer;
      padding: 0.15rem;
      display: inline-flex;
      align-items: center;
      justify-content: center;
    }}
    button.del-btn:hover {{ color: #b91c1c; background: #fef2f2; border-color: #fecaca; }}
    button.line {{
      background: none;
      border: none;
      padding: 1px 4px;
      margin-left: -4px;
      font: inherit;
      color: inherit;
      cursor: pointer;
      text-align: left;
      border-radius: 3px;
    }}
    button.line:hover {{ background: rgba(0, 0, 0, 0.06); }}
    li.done button.line {{ text-decoration: line-through; color: #666666; }}
    form.add {{ display: flex; gap: 6px; }}
    form.add input {{ flex: 1; font: inherit; padding: 2px 6px; }}
    form.add button {{ font: inherit; padding: 2px 8px; }}
    form.edit {{ display: flex; align-items: center; gap: 0.4rem; flex: 1; min-width: 0; }}
    form.edit input {{ font: inherit; padding: 2px 6px; min-width: 0; flex: 1; }}
    button, a {{ font: inherit; }}
    @media (prefers-color-scheme: dark) {{
      body {{ background: #18181b; color: #f4f4f5; }}
      p.remaining, li.done button.line {{ color: #a1a1aa; }}
      button.line:hover {{ background: rgba(255, 255, 255, 0.09); }}
      button.del-btn {{ color: #a1a1aa; }}
      button.del-btn:hover {{ color: #fca5a5; background: #2a1414; border-color: #7f1d1d; }}
      form.add input, form.edit input {{ background: #27272a; color: #f4f4f5; border: 1px solid #3f3f46; }}
      a {{ color: #93c5fd; }}
    }}
  </style>
</head>
<body>
  <main>
    <h1>To-dos</h1>
    <p class="remaining">{remaining()}</p>
    <ul>
{items}
    </ul>
    <form class="add" method="post" action="/todos">
      <input name="title" placeholder="What needs doing?" aria-label="New to-do">
      <button type="submit">Add</button>
    </form>
  </main>
</body>
</html>
"""


@app.get("/", response_class=HTMLResponse)
def page(edit: str | None = None) -> str:
    """The to-do page, with the to-do named by ``edit`` open for inline editing when it exists."""
    editing_id: int | None = None
    if edit is not None:
        try:
            candidate = int(edit)
        except ValueError:
            candidate = None
        if candidate is not None and any(todo.id == candidate for todo in todos):
            editing_id = candidate
    return render(editing_id)


@app.post("/todos")
def create(title: Annotated[str, Form()] = "") -> RedirectResponse:
    """Add a to-do from the form, then send the browser back to the page.

    A blank title is ignored rather than refused, so the page simply reloads unchanged.
    """
    cleaned = title.strip()
    if cleaned:
        add(cleaned)
    return RedirectResponse("/", status_code=303)


@app.post("/todos/{todo_id}/toggle")
def toggle(todo_id: int) -> RedirectResponse:
    """Flip one to-do between done and undone, then send the browser back to the page. An
    unknown id is 404."""
    todo = next((one for one in todos if one.id == todo_id), None)
    if todo is None:
        raise HTTPException(status_code=404, detail="There is no such to-do.")
    todo.done = not todo.done
    return RedirectResponse("/", status_code=303)


@app.post("/todos/{todo_id}/delete")
def delete_todo(todo_id: int) -> RedirectResponse:
    """Remove one to-do from the list, then send the browser back to the page. An unknown id
    is 404, and nothing else in the list moves."""
    todo = next((one for one in todos if one.id == todo_id), None)
    if todo is None:
        raise HTTPException(status_code=404, detail="There is no such to-do.")
    todos.remove(todo)
    return RedirectResponse("/", status_code=303)


@app.post("/todos/{todo_id}/title")
def edit_title(todo_id: int, title: Annotated[str, Form()] = "") -> RedirectResponse:
    """Change one to-do's title from the inline form, then send the browser back to the page.

    A blank title is ignored rather than refused, like adding. An unknown id is 404.
    """
    todo = next((one for one in todos if one.id == todo_id), None)
    if todo is None:
        raise HTTPException(status_code=404, detail="There is no such to-do.")
    cleaned = title.strip()
    if cleaned:
        todo.title = cleaned
    return RedirectResponse("/", status_code=303)


reset()
