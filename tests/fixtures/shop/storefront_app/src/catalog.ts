import { api } from './client'

export function loadBooks() {
  return fetch('/api/v1/books')
}

export function loadBook(id: string) {
  return fetch(`/api/v1/books/${id}`)
}

export function booksFromClient() {
  return api.listBooks()
}

// fetch('/api/v1/commented-out-route')
