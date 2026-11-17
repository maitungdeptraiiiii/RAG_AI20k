import type { ChatAnswer, Figure } from './api';
export type Message = { role: 'user' | 'assistant'; text: string; response?: ChatAnswer };
export const LOCATION_MARK = '📍 ';
// Câu hỏi của người dùng ngay trước câu trả lời `index` (để hỏi lại kèm vị trí)
export function questionBefore(messages: Message[], index: number) {
  const user = messages.slice(0, index).reverse().find(message => message.role === 'user');
  return user ? user.text.replace(LOCATION_MARK, '') : '';
}
const FIGURE_REF = /\n*Xem số [^\n]*trên hình [^\n]*\.\s*$/;
export function answerText(message: Message) { return message.response?.figures?.length ? message.text.replace(FIGURE_REF, '') : message.text; }
export function groupFigures(figures: Figure[] = []) { const groups = new Map<string, { figure: Figure; callouts: Figure[] }>(); for (const figure of figures) { const group = groups.get(figure.figure_id) ?? { figure, callouts: [] }; group.callouts.push(figure); groups.set(figure.figure_id, group); } return [...groups.values()]; }
