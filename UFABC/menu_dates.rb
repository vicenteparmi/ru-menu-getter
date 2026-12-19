# frozen_string_literal: true

require 'date'

module UfabcMenuDates
  def self.resolve(label, today:)
    match = label.match(/\A(\d{1,2})\/(\d{1,2})\z/)
    raise ArgumentError, "Data inválida na fonte UFABC: #{label.inspect}" unless match

    day, month = match.captures.map(&:to_i)
    candidates = [today.year - 1, today.year, today.year + 1].each_with_object([]) do |year, dates|
      next unless Date.valid_date?(year, month, day)
      date = Date.new(year, month, day)
      dates << date if (today - 14..today + 14).cover?(date)
    end
    raise ArgumentError, "Data fora da janela de coleta UFABC: #{label}" unless candidates.size == 1
    candidates.first.iso8601
  end
end
