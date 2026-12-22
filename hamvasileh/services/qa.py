"""Public questions & answers on listings ("Does the drill come with bits?")."""
from typing import List

from ..domain.enums import NotificationKind
from ..domain.models import Question
from ..exceptions import InvalidStateError, NotFoundError, PermissionDeniedError, ValidationError
from ..utils import percent, truncate
from .common import (get_item, get_user, get_verified_user, require_not_blocked,
                     require_same_university, require_text)
from .context import BaseService


class QuestionService(BaseService):
    def ask(self, user_id: int, item_id: int, body: str) -> Question:
        text = require_text(body, "متن پرسش", self.ctx.settings.max_question_length)
        with self._uow() as uow:
            asker = get_verified_user(uow, user_id)
            item = get_item(uow, item_id)
            if item.owner_id == user_id:
                raise ValidationError("نمی‌توانید دربارهٔ وسیلهٔ خودتان پرسش ثبت کنید.")
            owner = get_user(uow, item.owner_id)
            require_same_university(asker, owner)
            require_not_blocked(uow, user_id, owner.id)
            q = Question(item_id=item.id, asker_id=user_id, body=text, created_at=self._now())
            uow.questions.add(q)
            title = item.title
        self._notify(item.owner_id, NotificationKind.QUESTION_ASKED,
                     f"پرسش تازه دربارهٔ «{title}»: {truncate(text, 60)}")
        return q

    def answer(self, owner_id: int, question_id: int, answer: str) -> Question:
        text = require_text(answer, "متن پاسخ", self.ctx.settings.max_question_length)
        with self._uow() as uow:
            q = self._get(uow, question_id)
            item = get_item(uow, q.item_id)
            if item.owner_id != owner_id:
                raise PermissionDeniedError("فقط مالک وسیله می‌تواند پاسخ دهد.")
            if q.hidden:
                raise InvalidStateError("این پرسش پنهان شده است.")
            q.answer = text
            q.answered_at = self._now()
            uow.questions.update(q)
            title = item.title
        self._notify(q.asker_id, NotificationKind.QUESTION_ANSWERED,
                     f"مالک «{title}» به پرسش شما پاسخ داد.")
        return q

    def hide(self, user_id: int, question_id: int) -> Question:
        """Owner of the item or an admin can hide an inappropriate question."""
        with self._uow() as uow:
            q = self._get(uow, question_id)
            user = get_user(uow, user_id)
            item = get_item(uow, q.item_id)
            if not (user.is_admin or item.owner_id == user_id):
                raise PermissionDeniedError("اجازهٔ پنهان کردن این پرسش را ندارید.")
            q.hidden = True
            uow.questions.update(q)
        return q

    def delete_own(self, user_id: int, question_id: int) -> None:
        with self._uow() as uow:
            q = self._get(uow, question_id)
            if q.asker_id != user_id:
                raise PermissionDeniedError("فقط پرسشگر می‌تواند پرسش را حذف کند.")
            if q.is_answered:
                raise InvalidStateError("پرسشی که پاسخ گرفته قابل حذف نیست.")
            uow.questions.delete(q.id)

    def list_for_item(self, viewer_id: int, item_id: int) -> List[Question]:
        """Visible Q&A of a listing; the owner and admins also see hidden ones."""
        with self._uow() as uow:
            viewer = get_user(uow, viewer_id)
            item = get_item(uow, item_id)
            rows = uow.questions.list_for_item(item_id)
            if viewer.is_admin or item.owner_id == viewer_id:
                return rows
            return [q for q in rows if not q.hidden]

    def unanswered_for_owner(self, owner_id: int) -> List[Question]:
        with self._uow() as uow:
            get_user(uow, owner_id)
            out: List[Question] = []
            for item in uow.items.list_by_owner(owner_id):
                out.extend(q for q in uow.questions.list_for_item(item.id)
                           if not q.is_answered and not q.hidden)
        return sorted(out, key=lambda q: q.id)

    def my_questions(self, user_id: int) -> List[Question]:
        with self._uow() as uow:
            return uow.questions.list_by_asker(user_id)

    def answer_rate(self, owner_id: int) -> float:
        """Percentage of (visible) questions the owner has answered."""
        with self._uow() as uow:
            qs = [q for item in uow.items.list_by_owner(owner_id)
                  for q in uow.questions.list_for_item(item.id) if not q.hidden]
        return percent(sum(1 for q in qs if q.is_answered), len(qs))

    @staticmethod
    def _get(uow, question_id: int) -> Question:
        q = uow.questions.get(question_id)
        if q is None:
            raise NotFoundError("پرسش پیدا نشد.")
        return q
