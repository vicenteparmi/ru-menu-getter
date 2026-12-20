# frozen_string_literal: true

require 'date'

module CollectionPauses
  class Error < StandardError; end

  module_function

  def day(value)
    return value if value.is_a?(Date)
    raise Error, 'collectionPauses: datas devem usar YYYY-MM-DD' unless value.is_a?(String) && value.match?(/\A[0-9]{4}-[0-9]{2}-[0-9]{2}\z/)
    Date.iso8601(value)
  rescue Date::Error
    raise Error, 'collectionPauses: data inválida'
  end

  def today
    Time.now.getlocal('-03:00').to_date
  end

  def parse(raw)
    return [] if raw.nil?
    raise Error, 'collectionPauses deve ser um mapa' unless raw.is_a?(Hash)
    raw.values.each_with_object([]) do |item, intervals|
      raise Error, 'Intervalo inválido em collectionPauses' unless item.is_a?(Hash)
      first = day(item['startDate'])
      last = day(item['endDate'])
      raise Error, 'collectionPauses: início posterior ao fim' if first > last
      pause_collection = item.fetch('pauseCollection', true)
      unless pause_collection == true || pause_collection == false
        raise Error, 'collectionPauses: pauseCollection deve ser booleano'
      end
      intervals << (first..last) if pause_collection
    end
  end

  def load(city, restaurant)
    path = "menus/#{city}/rus/#{restaurant}/collectionPauses"
    raw = begin
      yield path
    rescue StandardError
      raise Error, "Não foi possível consultar collectionPauses em #{city}/#{restaurant}", cause: nil
    end
    parse(raw)
  end

  def for_client(client, city, restaurant)
    load(city, restaurant) do |path|
      response = client.get(path)
      raise Error unless response.success?
      response.body
    end
  end

  def active?(intervals, date)
    intervals.any? { |interval| interval.cover?(day(date)) }
  end
end
