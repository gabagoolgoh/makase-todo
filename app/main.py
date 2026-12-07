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
    """One to-do's list item: its escaped title, struck through once it is done, with *Done*
    and *Edit* beside it, or, when ``editing_id`` is its id, an inline form with *Save* and
    *Cancel* for changing the title."""
    if todo.id == editing_id:
        return (
            f'      <li class="todo editing">'
            f'<form class="edit" method="post" action="/todos/{todo.id}/title">'
            f'<input name="title" value="{html.escape(todo.title)}" aria-label="Title">'
            '<button type="submit">Save</button>'
            '<a href="/">Cancel</a>'
            "</form></li>"
        )
    title = html.escape(todo.title)
    edit = f'<a class="edit" href="/?edit={todo.id}">Edit</a>'
    if todo.done:
        return f'      <li class="todo done"><s>{title}</s> {edit}</li>'
    done = (
        f'<form class="done" method="post" action="/todos/{todo.id}/done">'
        '<button type="submit">Done</button></form>'
    )
    return f'      <li class="todo">{title} {done} {edit}</li>'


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
    body {{ font-family: system-ui, sans-serif; max-width: 32rem; margin: 2rem auto; }}
    body {{ padding: 0 1rem; }}
    body {{ font-size: 14px; }}
    ul {{ padding-left: 1.2rem; }}
    li {{ margin: 0.3rem 0; display: flex; align-items: center; gap: 0.4rem; flex-wrap: wrap; }}
    form.add {{ display: flex; gap: 0.5rem; margin-top: 1rem; }}
    form.add input {{ flex: 1; }}
    form.done {{ display: inline; }}
    form.edit {{ display: flex; align-items: center; gap: 0.4rem; flex: 1; min-width: 0; }}
    form.edit input {{ font: inherit; padding: 2px 6px; min-width: 0; flex: 1; }}
    button, a {{ font: inherit; }}
    @media (prefers-color-scheme: dark) {{
      body {{ background: #18181b; color: #f4f4f5; }}
      input, button {{ background: #27272a; color: #f4f4f5; border: 1px solid #52525b; border-radius: 3px; }}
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


@app.post("/todos/{todo_id}/done")
def mark_done(todo_id: int) -> RedirectResponse:
    """Mark one to-do done, then send the browser back to the page. An unknown id is 404."""
    todo = next((one for one in todos if one.id == todo_id), None)
    if todo is None:
        raise HTTPException(status_code=404, detail="There is no such to-do.")
    todo.done = True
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
