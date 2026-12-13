import axios from 'axios'
import { api } from './client'

export function placeOrder(order: object) {
  return fetch('/api/v1/orders', { method: 'POST', body: JSON.stringify(order) })
}

export function myOrders() {
  return axios.get('/api/v1/orders')
}

export function changeOrder(id: string, patch: object) {
  return axios.put(`/api/v1/orders/${id}`, patch)
}

export function addBook(book: object) {
  return axios.post('/api/v1/books', book)
}

export function cancelOrders() {
  return fetch('/api/v1/orders', { method: 'DELETE' })
}

export function loadAnything(url: string) {
  return fetch(url)
}

export function dropBook() {
  return api.removeBook(1)
}

export function lookup(cache: Map<string, string>) {
  return cache.get('books')
}
