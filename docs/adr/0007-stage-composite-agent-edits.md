# Stage composite Agent edits and commit them atomically

Composite Agent tasks can fail after expensive analysis or leave dependent edits out of sync if steps commit individually. Stage changes in a Draft Edit Plan, reuse valid results on retry, and commit the confirmed plan as one Project Revision with one grouped undo. A change to the underlying Project Revision invalidates approval and requires revalidation before a new confirmation.
