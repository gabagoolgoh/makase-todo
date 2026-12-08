import html
import re
from collections.abc import Iterator

import pytest
from app import main
from fastapi.testclient import TestClient

client = TestClient(main.app)


@pytest.fixture(autouse=True)
def fresh_list() -> Iterator[None]:
    main.reset()
    client.cookies.clear()
    yield


def test_the_page_lists_the_seeded_todos() -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert main.todos, "the page should open with some to-dos already on it"
    for todo in main.todos:
        assert todo.title in response.text


def test_adding_a_todo_shows_it_on_the_page() -> None:
    response = client.post("/todos", data={"title": "Fix the bike"}, follow_redirects=False)

    assert response.status_code == 303
    assert response.headers["location"] == "/"
    assert "Fix the bike" in client.get("/").text


def test_a_blank_title_is_ignored() -> None:
    before = client.get("/").text

    response = client.post("/todos", data={"title": "   "}, follow_redirects=False)

    assert response.status_code == 303
    assert client.get("/").text == before


def test_a_done_todo_is_drawn_differently() -> None:
    todo = main.add("Post the letter")
    not_done = client.get("/").text

    todo.done = True
    done = client.get("/").text

    assert "Post the letter" in not_done
    assert "Post the letter" in done
    assert done != not_done


def test_a_title_is_escaped() -> None:
    client.post("/todos", data={"title": "<b>bold</b>"})

    page = client.get("/").text
    assert "&lt;b&gt;bold&lt;/b&gt;" in page
    assert "<b>bold</b>" not in page


def todo_line(page: str, todo_id: int) -> str:
    marker = f'action="/todos/{todo_id}/toggle"'
    for chunk in page.split("</li>"):
        if marker in chunk:
            return chunk
    raise AssertionError(f"no toggle line for to-do {todo_id}")


def test_case_1_no_done_button_and_clickable_lines() -> None:
    page = client.get("/").text

    assert not re.search(r"<button[^>]*>\s*Done\s*</button>", page)
    for todo in main.todos:
        line = todo_line(page, todo.id)
        assert todo.title in line
        if todo.done:
            assert "<s>" in line
        else:
            assert "<s>" not in line


def test_case_2_clicking_an_undone_line_marks_it_done_and_decrements_remaining() -> None:
    todo = next(one for one in main.todos if not one.done)
    assert "4 left" in client.get("/").text

    response = client.post(f"/todos/{todo.id}/toggle", follow_redirects=False)

    assert response.status_code == 303
    assert response.headers["location"] == "/"
    assert todo.done
    page = client.get("/").text
    assert "3 left" in page
    assert f"<s>{todo.title}</s>" in todo_line(page, todo.id)


def test_case_3_clicking_a_done_line_marks_it_undone_and_increments_remaining() -> None:
    todo = next(one for one in main.todos if one.done)
    assert "4 left" in client.get("/").text

    response = client.post(f"/todos/{todo.id}/toggle", follow_redirects=False)

    assert response.status_code == 303
    assert response.headers["location"] == "/"
    assert not todo.done
    page = client.get("/").text
    assert "5 left" in page
    assert "<s>" not in todo_line(page, todo.id)


def test_case_4_repeated_clicks_alternate_done_and_remaining() -> None:
    todo = next(one for one in main.todos if not one.done)

    for done, count in ((True, "3 left"), (False, "4 left"), (True, "3 left")):
        response = client.post(f"/todos/{todo.id}/toggle", follow_redirects=False)

        assert response.status_code == 303
        assert todo.done is done
        assert count in client.get("/").text


def test_case_5_unknown_todo_toggle_is_404_and_changes_nothing() -> None:
    before = [one.done for one in main.todos]
    unknown = max(one.id for one in main.todos) + 1

    response = client.post(f"/todos/{unknown}/toggle", follow_redirects=False)

    assert response.status_code == 404
    assert [one.done for one in main.todos] == before


def test_case_6_escaped_title_toggles_both_ways() -> None:
    client.post("/todos", data={"title": "<b>bold</b>"})
    todo = main.todos[-1]

    page = client.get("/").text
    assert "&lt;b&gt;bold&lt;/b&gt;" in page
    assert "<b>bold</b>" not in page

    response = client.post(f"/todos/{todo.id}/toggle", follow_redirects=False)
    assert response.status_code == 303
    assert todo.done
    page = client.get("/").text
    assert "&lt;b&gt;bold&lt;/b&gt;" in todo_line(page, todo.id)
    assert "<b>bold</b>" not in page

    response = client.post(f"/todos/{todo.id}/toggle", follow_redirects=False)
    assert response.status_code == 303
    assert not todo.done
    page = client.get("/").text
    assert "&lt;b&gt;bold&lt;/b&gt;" in todo_line(page, todo.id)
    assert "<b>bold</b>" not in page


def test_case_7_empty_list_shows_nothing_left_without_todo_lines() -> None:
    main.todos.clear()

    page = client.get("/").text

    assert "Nothing left" in page
    assert not re.search(r"<button[^>]*>\s*Done\s*</button>", page)
    assert 'action="/todos/' not in page


def test_the_page_shows_how_many_are_left() -> None:
    assert "4 left" in client.get("/").text

    client.post("/todos", data={"title": "Fix the bike"})

    assert "5 left" in client.get("/").text


def test_the_page_says_nothing_left_when_all_are_done() -> None:
    for todo in main.todos:
        todo.done = True

    page = client.get("/").text

    assert "Nothing left" in page
    assert "0 left" not in page


def _rows(page: str) -> list[str]:
    """Each list item on the page, as its own HTML string."""
    return re.findall(r"<li\b[^>]*>.*?</li>", page, re.S)


def _row_with(page: str, needle: str) -> str:
    """The one list item that contains ``needle``."""
    matches = [row for row in _rows(page) if needle in row]
    assert len(matches) == 1, f"expected one row containing {needle!r}, found {len(matches)}"
    return matches[0]


def _title_forms(page: str) -> list[str]:
    """Every inline title-edit form on the page."""
    return re.findall(r'action="/todos/\d+/title"', page)


def test_case_1_every_row_has_an_edit_control_and_no_form_is_open() -> None:
    page = client.get("/").text

    assert any(todo.done for todo in main.todos)
    assert any(not todo.done for todo in main.todos)
    for todo in main.todos:
        row = _row_with(page, f'href="/?edit={todo.id}"')
        assert f'action="/todos/{todo.id}/title"' not in row
    assert _title_forms(page) == []


def test_case_2_only_the_requested_active_row_opens_the_inline_form() -> None:
    todo = next(one for one in main.todos if not one.done)

    page = client.get("/", params={"edit": todo.id}).text

    row = _row_with(page, f'action="/todos/{todo.id}/title"')
    assert f'value="{todo.title}"' in row
    assert "Save" in row
    assert 'href="/"' in row
    assert "Cancel" in row
    assert _title_forms(page) == [f'action="/todos/{todo.id}/title"']
    for other in main.todos:
        if other.id != todo.id:
            assert f'action="/todos/{other.id}/title"' not in page
            assert f'href="/?edit={other.id}"' in page


def test_case_3_a_done_todo_opens_the_inline_form_and_stays_done() -> None:
    todo = next(one for one in main.todos if one.done)

    page = client.get("/", params={"edit": todo.id}).text

    row = _row_with(page, f'action="/todos/{todo.id}/title"')
    assert f'value="{todo.title}"' in row
    assert todo.done
    assert _title_forms(page) == [f'action="/todos/{todo.id}/title"']
    assert f"<s>{html.escape(todo.title)}</s>" in client.get("/").text


def test_case_4_special_characters_are_escaped_in_the_input_and_the_page() -> None:
    todo = main.add('<b> & "quoted" </b>')

    editing = client.get("/", params={"edit": todo.id}).text

    assert 'value="&lt;b&gt; &amp; &quot;quoted&quot; &lt;/b&gt;"' in editing
    assert "<b>" not in editing
    page = client.get("/").text
    assert "&lt;b&gt; &amp; &quot;quoted&quot; &lt;/b&gt;" in page
    assert "<b>" not in page


@pytest.mark.parametrize("edit", ["not-a-number", "9999"])
def test_case_9_a_bad_edit_parameter_renders_the_normal_list(edit: str) -> None:
    response = client.get("/", params={"edit": edit})

    assert response.status_code == 200
    assert _title_forms(response.text) == []
    for todo in main.todos:
        assert f'href="/?edit={todo.id}"' in response.text


def test_case_10_cancel_returns_to_the_list_with_the_todo_unchanged() -> None:
    todo = next(one for one in main.todos if not one.done)
    page = client.get("/", params={"edit": todo.id}).text
    row = _row_with(page, f'action="/todos/{todo.id}/title"')
    cancel = re.search(r'<a[^>]*href="([^"]*)"[^>]*>Cancel</a>', row)
    assert cancel is not None

    response = client.get(cancel.group(1))

    assert response.status_code == 200
    assert _title_forms(response.text) == []
    assert todo.title in response.text
    assert not todo.done


def test_case_5_a_non_blank_title_updates_only_the_title_and_redirects() -> None:
    todo = next(one for one in main.todos if not one.done)
    order = [one.id for one in main.todos]
    was_done = todo.done

    response = client.post(
        f"/todos/{todo.id}/title", data={"title": "  Call the plumber  "}, follow_redirects=False
    )

    assert response.status_code == 303
    assert response.headers["location"] == "/"
    assert todo.title == "Call the plumber"
    assert todo.done is was_done
    assert [one.id for one in main.todos] == order
    assert "Call the plumber" in client.get("/").text


def test_case_6_posting_the_same_title_keeps_it_and_the_done_state() -> None:
    todo = next(one for one in main.todos if one.done)
    before = todo.title
    was_done = todo.done

    response = client.post(
        f"/todos/{todo.id}/title", data={"title": todo.title}, follow_redirects=False
    )

    assert response.status_code == 303
    assert response.headers["location"] == "/"
    assert todo.title == before
    assert todo.done is was_done


@pytest.mark.parametrize("title", ["", "   ", "\t\n "])
def test_case_7_a_blank_title_leaves_the_title_unchanged(title: str) -> None:
    todo = main.todos[0]
    before = todo.title

    response = client.post(
        f"/todos/{todo.id}/title", data={"title": title}, follow_redirects=False
    )

    assert response.status_code == 303
    assert response.headers["location"] == "/"
    assert todo.title == before


def test_case_8_an_unknown_todo_is_404_and_changes_nothing() -> None:
    before = [(one.id, one.title, one.done) for one in main.todos]
    unknown = max(one.id for one in main.todos) + 1

    response = client.post(
        f"/todos/{unknown}/title", data={"title": "Nope"}, follow_redirects=False
    )

    assert response.status_code == 404
    assert [(one.id, one.title, one.done) for one in main.todos] == before


def _delete_form(row: str, todo_id: int) -> str:
    """The cross icon delete form for ``todo_id`` inside ``row``."""
    match = re.search(rf'<form[^>]*action="/todos/{todo_id}/delete"[^>]*>.*?</form>', row, re.S)
    assert match is not None, f"no delete form for to-do {todo_id}"
    return match.group(0)


def test_case_1_deleting_an_open_todo_removes_it_and_decrements_remaining() -> None:
    todo = next(one for one in main.todos if not one.done)
    assert "4 left" in client.get("/").text

    response = client.post(f"/todos/{todo.id}/delete", follow_redirects=False)

    assert response.status_code == 303
    assert response.headers["location"] == "/"
    assert all(one.id != todo.id for one in main.todos)
    page = client.get("/").text
    assert todo.title not in page
    assert "3 left" in page


def test_case_2_deleting_a_done_todo_removes_it_and_leaves_remaining() -> None:
    todo = next(one for one in main.todos if one.done)
    assert "4 left" in client.get("/").text

    response = client.post(f"/todos/{todo.id}/delete", follow_redirects=False)

    assert response.status_code == 303
    assert response.headers["location"] == "/"
    assert all(one.id != todo.id for one in main.todos)
    page = client.get("/").text
    assert todo.title not in page
    assert "4 left" in page


def test_case_3_deleting_the_last_open_todo_shows_nothing_left() -> None:
    todo = next(one for one in main.todos if not one.done)
    for other in main.todos:
        if other.id != todo.id:
            other.done = True

    response = client.post(f"/todos/{todo.id}/delete", follow_redirects=False)

    assert response.status_code == 303
    assert response.headers["location"] == "/"
    assert all(one.id != todo.id for one in main.todos)
    page = client.get("/").text
    assert "Nothing left" in page
    assert "0 left" not in page


def test_case_4_deleting_every_todo_leaves_an_empty_list_with_the_add_form() -> None:
    for todo in list(main.todos):
        response = client.post(f"/todos/{todo.id}/delete", follow_redirects=False)
        assert response.status_code == 303
        assert response.headers["location"] == "/"

    assert main.todos == []
    page = client.get("/").text
    assert "Nothing left" in page
    assert 'action="/todos"' in page
    assert 'action="/todos/' not in page


def test_case_5_an_unknown_delete_is_404_and_changes_nothing() -> None:
    before = [(one.id, one.title, one.done) for one in main.todos]
    unknown = max(one.id for one in main.todos) + 1

    response = client.post(f"/todos/{unknown}/delete", follow_redirects=False)

    assert response.status_code == 404
    assert [(one.id, one.title, one.done) for one in main.todos] == before


def test_case_6_repeating_a_delete_is_404_and_leaves_the_rest_alone() -> None:
    todo = next(one for one in main.todos if not one.done)
    first = client.post(f"/todos/{todo.id}/delete", follow_redirects=False)
    assert first.status_code == 303
    after = [(one.id, one.title, one.done) for one in main.todos]

    second = client.post(f"/todos/{todo.id}/delete", follow_redirects=False)

    assert second.status_code == 404
    assert [(one.id, one.title, one.done) for one in main.todos] == after


def test_case_7_deleting_one_leaves_the_order_and_done_states_of_the_rest() -> None:
    todo = next(one for one in main.todos if not one.done)
    before = [(one.id, one.title, one.done) for one in main.todos if one.id != todo.id]

    response = client.post(f"/todos/{todo.id}/delete", follow_redirects=False)

    assert response.status_code == 303
    after = [(one.id, one.title, one.done) for one in main.todos]
    assert after == before


def test_case_8_adding_after_a_delete_gets_a_fresh_id_and_is_rendered() -> None:
    before_ids = [one.id for one in main.todos]
    todo = main.todos[0]

    deleted = client.post(f"/todos/{todo.id}/delete", follow_redirects=False)
    assert deleted.status_code == 303
    response = client.post("/todos", data={"title": "Fix the bike"}, follow_redirects=False)

    assert response.status_code == 303
    added = main.todos[-1]
    assert added.title == "Fix the bike"
    assert added.id not in before_ids
    assert before_ids.count(added.id) == 0
    assert added.id not in [one.id for one in main.todos[:-1]]
    assert "Fix the bike" in client.get("/").text


def test_case_9_every_open_and_done_row_has_a_labelled_delete_form_of_its_own() -> None:
    page = client.get("/").text

    assert any(todo.done for todo in main.todos)
    assert any(not todo.done for todo in main.todos)
    for todo in main.todos:
        row = _row_with(page, f'action="/todos/{todo.id}/toggle"')
        form = _delete_form(row, todo.id)
        assert 'method="post"' in form
        assert "<svg" in form
        label = re.search(r'aria-label="([^"]+)"', form)
        assert label is not None
        assert "Delete" in label.group(1)
        # The delete form sits outside the row's toggle form: the toggle form closes first.
        assert row.index("</form>") < row.index(f'action="/todos/{todo.id}/delete"')


def _card(page: str) -> str:
    """The centred card element that holds the whole to-do page."""
    match = re.search(r"<main\b[^>]*>.*?</main>", page, re.S)
    assert match is not None, "the page has no <main> card"
    return match.group(0)


def test_006_case_1_the_seeded_page_renders_the_card_with_every_control() -> None:
    page = client.get("/").text
    card = _card(page)

    assert 'class="card"' in card
    assert "<h1>To-dos</h1>" in card
    assert "4 left" in card
    for todo in main.todos:
        row = _row_with(card, f'action="/todos/{todo.id}/toggle"')
        assert re.search(r'<button[^>]*class="line"[^>]*>.*?class="chk"', row, re.S)
        assert f'href="/?edit={todo.id}"' in row
        assert f'action="/todos/{todo.id}/delete"' in row
    assert re.search(r'<form class="add"[^>]*action="/todos"', card)


def test_006_case_2_an_empty_list_renders_the_card_with_nothing_left() -> None:
    main.todos.clear()

    page = client.get("/").text
    card = _card(page)

    assert 'class="card"' in card
    assert "Nothing left" in card
    assert _rows(page) == []
    assert re.search(r'<form class="add"[^>]*action="/todos"', card)


def test_006_case_3_all_done_renders_nothing_left_and_struck_titles() -> None:
    for todo in main.todos:
        todo.done = True

    page = client.get("/").text
    card = _card(page)

    assert 'class="card"' in card
    assert "Nothing left" in card
    assert "0 left" not in page
    for todo in main.todos:
        row = _row_with(card, f'action="/todos/{todo.id}/toggle"')
        assert f"<s>{html.escape(todo.title)}</s>" in row


def test_006_case_4_toggle_flips_done_and_the_remaining_count() -> None:
    todo = next(one for one in main.todos if not one.done)
    assert "4 left" in client.get("/").text

    response = client.post(f"/todos/{todo.id}/toggle", follow_redirects=False)

    assert response.status_code == 303
    assert response.headers["location"] == "/"
    assert todo.done
    page = client.get("/").text
    assert "3 left" in page
    row = _row_with(page, f'action="/todos/{todo.id}/toggle"')
    assert f"<s>{html.escape(todo.title)}</s>" in row

    response = client.post(f"/todos/{todo.id}/toggle", follow_redirects=False)

    assert response.status_code == 303
    assert not todo.done
    page = client.get("/").text
    assert "4 left" in page
    assert "<s>" not in _row_with(page, f'action="/todos/{todo.id}/toggle"')


def test_006_case_5_adding_escapes_the_title_and_a_blank_title_changes_nothing() -> None:
    response = client.post("/todos", data={"title": "<b>buy milk</b>"}, follow_redirects=False)

    assert response.status_code == 303
    assert response.headers["location"] == "/"
    page = client.get("/").text
    assert "&lt;b&gt;buy milk&lt;/b&gt;" in page
    assert "<b>buy milk</b>" not in page

    before = client.get("/").text
    response = client.post("/todos", data={"title": "   "}, follow_redirects=False)

    assert response.status_code == 303
    assert response.headers["location"] == "/"
    assert client.get("/").text == before


def test_006_case_6_only_the_requested_row_opens_the_edit_form() -> None:
    active = next(one for one in main.todos if not one.done)
    done = next(one for one in main.todos if one.done)
    for todo in (active, done):
        page = client.get("/", params={"edit": todo.id}).text
        row = _row_with(page, f'action="/todos/{todo.id}/title"')
        assert f'value="{html.escape(todo.title)}"' in row
        assert "Save" in row
        assert "Cancel" in row
        assert 'href="/"' in row
        assert _title_forms(page) == [f'action="/todos/{todo.id}/title"']

    for bad in ("not-a-number", "9999"):
        page = client.get("/", params={"edit": bad}).text
        assert _title_forms(page) == []
        for todo in main.todos:
            assert f'href="/?edit={todo.id}"' in page


def test_006_case_7_title_update_changes_only_that_title_and_blank_leaves_it() -> None:
    todo = next(one for one in main.todos if not one.done)
    order = [one.id for one in main.todos]
    was_done = todo.done

    response = client.post(
        f"/todos/{todo.id}/title", data={"title": "  Call the plumber  "}, follow_redirects=False
    )

    assert response.status_code == 303
    assert response.headers["location"] == "/"
    assert todo.title == "Call the plumber"
    assert todo.done is was_done
    assert [one.id for one in main.todos] == order
    assert "Call the plumber" in client.get("/").text

    response = client.post(f"/todos/{todo.id}/title", data={"title": "  "}, follow_redirects=False)

    assert response.status_code == 303
    assert response.headers["location"] == "/"
    assert todo.title == "Call the plumber"


def test_006_case_8_delete_removes_only_that_todo_and_keeps_the_form_a_sibling() -> None:
    todo = next(one for one in main.todos if not one.done)
    page = client.get("/").text
    row = _row_with(page, f'action="/todos/{todo.id}/toggle"')
    assert row.index("</form>") < row.index(f'action="/todos/{todo.id}/delete"')
    before = [(one.id, one.title, one.done) for one in main.todos if one.id != todo.id]

    response = client.post(f"/todos/{todo.id}/delete", follow_redirects=False)

    assert response.status_code == 303
    assert response.headers["location"] == "/"
    assert [(one.id, one.title, one.done) for one in main.todos] == before
    assert todo.title not in client.get("/").text


def test_006_case_9_unknown_ids_answer_404_and_change_nothing() -> None:
    before = [(one.id, one.title, one.done) for one in main.todos]
    unknown = max(one.id for one in main.todos) + 1

    for path, data in (
        (f"/todos/{unknown}/toggle", {}),
        (f"/todos/{unknown}/title", {"title": "Nope"}),
        (f"/todos/{unknown}/delete", {}),
    ):
        response = client.post(path, data=data, follow_redirects=False)
        assert response.status_code == 404

    assert [(one.id, one.title, one.done) for one in main.todos] == before


def test_007_case_1_every_row_has_a_grip_handle_data_id_and_is_draggable() -> None:
    page = client.get("/").text

    for todo in main.todos:
        row = _row_with(page, f'action="/todos/{todo.id}/toggle"')
        assert f'data-id="{todo.id}"' in row
        assert 'draggable="true"' in row
        assert 'class="grip"' in row
        assert "&#8942;&#8942;" in row


def test_007_case_2_the_editing_row_is_not_draggable_while_the_others_are() -> None:
    editing = next(one for one in main.todos if not one.done)

    page = client.get("/", params={"edit": editing.id}).text

    editing_row = _row_with(page, f'action="/todos/{editing.id}/title"')
    assert f'data-id="{editing.id}"' in editing_row
    assert 'class="grip"' in editing_row
    assert 'draggable="true"' not in editing_row
    for todo in main.todos:
        if todo.id == editing.id:
            continue
        row = _row_with(page, f'action="/todos/{todo.id}/toggle"')
        assert 'draggable="true"' in row


def _rendered_ids(page: str) -> list[int]:
    """The to-do ids in the order their rows appear on the page."""
    return [int(value) for value in re.findall(r'<li[^>]*data-id="(\d+)"', page)]


def test_007_case_3_a_valid_permutation_reorders_and_renders_in_the_new_order() -> None:
    ids = [todo.id for todo in main.todos]
    new_ids = list(reversed(ids))

    response = client.post("/todos/reorder", json={"ids": new_ids})

    assert response.status_code == 200
    assert [todo.id for todo in main.todos] == new_ids
    assert _rendered_ids(client.get("/").text) == new_ids


def test_007_case_4_the_existing_order_is_a_no_op() -> None:
    ids = [todo.id for todo in main.todos]

    response = client.post("/todos/reorder", json={"ids": ids})

    assert response.status_code == 200
    assert [todo.id for todo in main.todos] == ids


def test_007_case_5_empty_ids_are_accepted_only_for_an_empty_list() -> None:
    main.todos.clear()

    response = client.post("/todos/reorder", json={"ids": []})

    assert response.status_code == 200
    assert main.todos == []

    main.reset()
    before = [todo.id for todo in main.todos]

    response = client.post("/todos/reorder", json={"ids": []})

    assert response.status_code == 400
    assert [todo.id for todo in main.todos] == before


@pytest.mark.parametrize("kind", ["missing", "unknown", "duplicate"])
def test_007_case_6_missing_unknown_or_duplicate_ids_are_rejected(kind: str) -> None:
    ids = [todo.id for todo in main.todos]
    if kind == "missing":
        payload = ids[:-1]
    elif kind == "unknown":
        payload = ids[:-1] + [max(ids) + 100]
    else:
        payload = ids[:-1] + [ids[0]]

    response = client.post("/todos/reorder", json={"ids": payload})

    assert response.status_code == 400
    assert [todo.id for todo in main.todos] == ids


@pytest.mark.parametrize(
    "payload",
    [b"{", b'{"ids": ["not-an-integer"]}'],
    ids=["malformed-json", "non-integer-ids"],
)
def test_007_case_7_malformed_json_or_non_integer_ids_are_422(payload: bytes) -> None:
    before = [todo.id for todo in main.todos]

    response = client.post(
        "/todos/reorder", content=payload, headers={"content-type": "application/json"}
    )

    assert response.status_code == 422
    assert [todo.id for todo in main.todos] == before


def test_007_case_8_reordered_sequence_survives_toggle_edit_delete_and_add() -> None:
    new_ids = list(reversed([todo.id for todo in main.todos]))
    assert client.post("/todos/reorder", json={"ids": new_ids}).status_code == 200
    assert _rendered_ids(client.get("/").text) == new_ids

    toggled = new_ids[1]
    response = client.post(f"/todos/{toggled}/toggle", follow_redirects=False)
    assert response.status_code == 303
    assert [todo.id for todo in main.todos] == new_ids
    assert _rendered_ids(client.get("/").text) == new_ids

    edited = new_ids[2]
    response = client.post(
        f"/todos/{edited}/title", data={"title": "Renamed after reorder"}, follow_redirects=False
    )
    assert response.status_code == 303
    assert next(todo for todo in main.todos if todo.id == edited).title == "Renamed after reorder"
    assert [todo.id for todo in main.todos] == new_ids

    deleted = new_ids[0]
    response = client.post(f"/todos/{deleted}/delete", follow_redirects=False)
    assert response.status_code == 303
    after_delete = [todo_id for todo_id in new_ids if todo_id != deleted]
    assert [todo.id for todo in main.todos] == after_delete
    assert _rendered_ids(client.get("/").text) == after_delete

    response = client.post("/todos", data={"title": "Added after reorder"}, follow_redirects=False)
    assert response.status_code == 303
    added = main.todos[-1]
    assert added.title == "Added after reorder"
    assert [todo.id for todo in main.todos] == after_delete + [added.id]
    assert _rendered_ids(client.get("/").text) == after_delete + [added.id]


def _filter_links(page: str) -> dict[str, str]:
    """The All / Active / Done filter links, keyed by the view each one requests."""
    return {
        view: tag
        for tag, view in re.findall(
            r'(<a\b[^>]*href="/\?show=(all|active|done)"[^>]*>.*?</a>)', page, re.S
        )
    }


def _marked_view(page: str) -> str:
    """The one view whose filter link carries ``aria-current="page"``."""
    marked = [view for view, tag in _filter_links(page).items() if 'aria-current="page"' in tag]
    assert len(marked) == 1, f"expected one current filter link, found {marked}"
    return marked[0]


def test_008_case_1_first_visit_lists_everything_and_marks_all() -> None:
    page = client.get("/").text

    assert _rendered_ids(page) == [todo.id for todo in main.todos]
    links = _filter_links(page)
    assert set(links) == {"all", "active", "done"}
    assert ">All</a>" in links["all"]
    assert ">Active</a>" in links["active"]
    assert ">Done</a>" in links["done"]
    assert _marked_view(page) == "all"
    assert "4 left" in page
    assert page.index('class="remaining"') < page.index('href="/?show=all"') < page.index('<ul class="list"')


def test_008_case_2_active_view_lists_undone_and_sets_the_cookie() -> None:
    response = client.get("/?show=active")

    page = response.text
    assert _rendered_ids(page) == [todo.id for todo in main.todos if not todo.done]
    assert _marked_view(page) == "active"
    assert "4 left" in page
    assert response.cookies.get("show") == "active"


def test_008_case_3_done_view_lists_done_and_sets_the_cookie() -> None:
    response = client.get("/?show=done")

    page = response.text
    assert _rendered_ids(page) == [todo.id for todo in main.todos if todo.done]
    assert _marked_view(page) == "done"
    assert "4 left" in page
    assert response.cookies.get("show") == "done"


def test_008_case_4_the_cookie_keeps_the_active_view_on_a_plain_visit() -> None:
    client.get("/?show=active")

    page = client.get("/").text

    assert _marked_view(page) == "active"
    assert _rendered_ids(page) == [todo.id for todo in main.todos if not todo.done]


def test_008_case_5_adding_in_the_active_view_shows_the_new_todo_there() -> None:
    client.get("/?show=active")

    response = client.post("/todos", data={"title": "Fix the bike"})

    assert response.status_code == 200
    added = main.todos[-1]
    assert added.title == "Fix the bike"
    assert added.id in _rendered_ids(response.text)
    assert _marked_view(response.text) == "active"


def test_008_case_6_toggling_in_active_hides_it_there_and_shows_it_in_done() -> None:
    client.get("/?show=active")
    todo = next(one for one in main.todos if not one.done)

    response = client.post(f"/todos/{todo.id}/toggle")

    assert response.status_code == 200
    assert todo.done
    assert todo.id not in _rendered_ids(response.text)
    assert _marked_view(response.text) == "active"
    assert "3 left" in response.text

    client.get("/?show=done")
    page = client.get("/").text
    assert todo.id in _rendered_ids(page)
    assert _marked_view(page) == "done"


def test_008_case_7_toggling_back_in_done_hides_it_there_and_shows_it_in_active() -> None:
    client.get("/?show=done")
    todo = next(one for one in main.todos if one.done)

    response = client.post(f"/todos/{todo.id}/toggle")

    assert response.status_code == 200
    assert not todo.done
    assert todo.id not in _rendered_ids(response.text)
    assert _marked_view(response.text) == "done"

    client.get("/?show=active")
    page = client.get("/").text
    assert todo.id in _rendered_ids(page)
    assert _marked_view(page) == "active"


def test_008_case_8_delete_and_edit_keep_the_active_view() -> None:
    client.get("/?show=active")
    deleted = next(one for one in main.todos if not one.done)

    response = client.post(f"/todos/{deleted.id}/delete")

    assert response.status_code == 200
    assert deleted.id not in _rendered_ids(response.text)
    assert _marked_view(response.text) == "active"

    edited = next(one for one in main.todos if not one.done)
    response = client.post(f"/todos/{edited.id}/title", data={"title": "Renamed in place"})

    assert response.status_code == 200
    assert edited.title == "Renamed in place"
    assert "Renamed in place" in response.text
    assert edited.id in _rendered_ids(response.text)
    assert _marked_view(response.text) == "active"


def test_008_case_9_all_brings_everything_back_and_sets_the_cookie() -> None:
    client.get("/?show=done")

    response = client.get("/?show=all")

    page = response.text
    assert _rendered_ids(page) == [todo.id for todo in main.todos]
    assert _marked_view(page) == "all"
    assert response.cookies.get("show") == "all"


def test_008_case_10_unknown_values_are_ignored() -> None:
    client.get("/?show=active")

    response = client.get("/?show=bogus")

    assert _marked_view(response.text) == "active"
    assert response.cookies.get("show") is None
    assert client.cookies.get("show") == "active"

    client.cookies.clear()
    response = client.get("/?show=bogus")
    assert _marked_view(response.text) == "all"
    assert response.cookies.get("show") is None

    client.cookies.set("show", "bogus")
    page = client.get("/").text
    assert _marked_view(page) == "all"
    assert _rendered_ids(page) == [todo.id for todo in main.todos]


def test_008_case_11_empty_views_say_which_kind_is_empty() -> None:
    for todo in main.todos:
        todo.done = False
    page = client.get("/?show=done").text
    assert 'class="empty"' in page
    assert "No done to-dos" in page
    assert _rows(page) == []
    assert re.search(r'<form class="add"[^>]*action="/todos"', page)

    for todo in main.todos:
        todo.done = True
    page = client.get("/?show=active").text
    assert "No active to-dos" in page
    assert "Nothing left" in page
    assert _rows(page) == []

    main.todos.clear()
    page = client.get("/?show=all").text
    assert "No to-dos" in page
    assert "Nothing left" in page
    assert _rows(page) == []
    assert re.search(r'<form class="add"[^>]*action="/todos"', page)


def test_008_case_12_edit_opens_only_for_a_row_the_view_shows() -> None:
    client.get("/?show=active")
    shown = next(one for one in main.todos if not one.done)
    hidden = next(one for one in main.todos if one.done)

    page = client.get("/", params={"edit": shown.id}).text
    assert _title_forms(page) == [f'action="/todos/{shown.id}/title"']
    assert _marked_view(page) == "active"

    page = client.get("/", params={"edit": hidden.id}).text
    assert _title_forms(page) == []
    assert _marked_view(page) == "active"
    assert hidden.id not in _rendered_ids(page)


def test_008_case_13_only_the_all_view_makes_rows_draggable() -> None:
    page = client.get("/?show=all").text
    for todo in main.todos:
        row = _row_with(page, f'action="/todos/{todo.id}/toggle"')
        assert 'draggable="true"' in row
        assert 'class="grip"' in row

    editing = next(one for one in main.todos if not one.done)
    page = client.get("/", params={"edit": editing.id}).text
    editing_row = _row_with(page, f'action="/todos/{editing.id}/title"')
    assert 'draggable="true"' not in editing_row
    for todo in main.todos:
        if todo.id != editing.id:
            assert 'draggable="true"' in _row_with(page, f'action="/todos/{todo.id}/toggle"')

    for view in ("active", "done"):
        page = client.get(f"/?show={view}").text
        rows = _rows(page)
        assert rows
        for row in rows:
            assert 'draggable="true"' not in row
            assert 'class="grip"' not in row

    client.get("/?show=active")
    shown = next(one for one in main.todos if not one.done)
    page = client.get("/", params={"edit": shown.id}).text
    row = _row_with(page, f'action="/todos/{shown.id}/title"')
    assert 'draggable="true"' not in row
    assert 'class="grip"' not in row


def test_008_case_14_an_escaped_title_stays_escaped_in_every_view_that_shows_it() -> None:
    todo = main.add("<b>bold</b>")

    for view in ("all", "active"):
        page = client.get(f"/?show={view}").text
        assert todo.id in _rendered_ids(page)
        assert "&lt;b&gt;bold&lt;/b&gt;" in todo_line(page, todo.id)
        assert "<b>bold</b>" not in page

    page = client.get("/?show=done").text
    assert todo.id not in _rendered_ids(page)

    client.post(f"/todos/{todo.id}/toggle")
    page = client.get("/?show=done").text
    assert todo.id in _rendered_ids(page)
    assert "&lt;b&gt;bold&lt;/b&gt;" in todo_line(page, todo.id)
    assert "<b>bold</b>" not in page
