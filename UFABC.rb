# Initial version: 2024-03-22
# Currently supports: RU ABC
# Author: @vicenteparmi

require 'firebase'
require 'open-uri'
require 'nokogiri'
require 'json'
require 'time'

# Create the array with all the info
data = {
  "abc" => {
    "rus" => {
      "abc" => {
        "url" => "https://proap.ufabc.edu.br/nutricao-e-restaurantes-universitarios/cardapio-semanal"
      },
    },
  },
}

require_relative 'UFABC/source_http'
require_relative 'UFABC/menu_dates'
require_relative 'collection_pauses'
require_relative 'UFRGS/menu_format'

# Function to scrape the menu
def scrape_menu(name, url, city, firebase, pauses)
  # Fetch the HTML content of the page

  puts "[GETTING DATA > #{city} > #{name}] Starting..."

  html_content = UfabcSource.get(url)

  # Parse the HTML content with Nokogiri
  page_data = Nokogiri::HTML(html_content)

  # Filter doc content to get only the menu (inside the div with the class "cardapio-semanal")
  doc = page_data.css(".cardapio-semanal")

  # Initialize the arrays to store the scraped data
  menu = []

  # Get the date of all the menus. The date is in the format 18/03 (day/month) and is inside a css class called "span8", inside a table that can be fount as
  dates = doc.css(".span8").map { |date| date.text ? date.text.split.first : nil }.compact

  raise 'Nenhuma data de cardápio encontrada na fonte UFABC' if dates.empty?

  # Parse the date to the format YYYY-MM-DD
  today = CollectionPauses.today
  dates = dates.map { |label| UfabcMenuDates.resolve(label, today: today) }
  raise 'Datas duplicadas na fonte UFABC' unless dates.uniq.size == dates.size

  # Get the menu of all the meals. The menu is in the format:
  # Almoço:
  #  * item 1
  #  * item 2
  #  * ...
  #
  # Jantar:
  #  * item 1
  #  * item 2
  #  * ...
  #
  # Saladas:
  #  * item 1
  #  * item 2
  #  * ...
  #
  # Sobremesas:
  #  * item 1
  #  * item 2
  #  * ...
  # 
  # Inside a table row (tr) that doesnt have the class "bgCinza". The meal title (Almoço, Jantar, etc) is inside h3 tags. The content is inside a ul with class "listagem"

  almoco = doc.css("tr:not(.bgCinza) h3:contains('Almoço') + ul").map { |menu| menu.css("li").map { |item| item.text } }
  jantar = doc.css("tr:not(.bgCinza) h3:contains('Jantar') + ul").map { |menu| menu.css("li").map { |item| item.text } }

  # Append saladas and sobremesas to almoço and jantar
  almoco = almoco.map.with_index do |menu, index|
    if menu.nil?
      menu = ["Sem refeições disponíveis"]
    else
      saladas = doc.css("tr:not(.bgCinza) h3:contains('Saladas') + ul")[index].css("li").map { |item| item.text }
      sobremesas = doc.css("tr:not(.bgCinza) h3:contains('Sobremesas') + ul")[index].css("li").map { |item| item.text }
      menu += saladas
      menu += sobremesas
    end
    menu
  end

  jantar = jantar.map.with_index do |menu, index|
    if menu.nil? || menu.empty?
      menu = ["Sem refeições disponíveis"]
    else
      saladas = doc.css("tr:not(.bgCinza) h3:contains('Saladas') + ul")[index].css("li").map { |item| item.text }
      sobremesas = doc.css("tr:not(.bgCinza) h3:contains('Sobremesas') + ul")[index].css("li").map { |item| item.text }
      menu += saladas
      menu += sobremesas
    end
    menu
  end

  unless almoco.length == dates.length && jantar.length == dates.length
    raise "Cardápio UFABC desalinhado: #{dates.length} datas, #{almoco.length} almoços, #{jantar.length} jantares"
  end

  # Make a element for each date
  for i in 0..dates.length-1
    # Get the date and weekday
    date = dates[i]

    # Get the weekday in portuguese
    weekdays = {
      'Sunday' => 'Domingo',
      'Monday' => 'Segunda-feira',
      'Tuesday' => 'Terça-feira',
      'Wednesday' => 'Quarta-feira',
      'Thursday' => 'Quinta-feira',
      'Friday' => 'Sexta-feira',
      'Saturday' => 'Sábado'
    }

    weekday = weekdays[Time.parse(date).strftime("%A")]

    # Get the menu
    element = [
      date,
      weekday,
      [["Sem refeições disponíveis"], MenuFormat.meal(almoco[i]), MenuFormat.meal(jantar[i])],
      Time.now.to_i
    ]

    menu[i] = element
  end

  # Check if the menu already exists for each date, if not, push new menu
  menu.each do |element|
    next if CollectionPauses.active?(pauses, element[0])
    # Update the database (directly to archive path)
    response = firebase.set("archive/menus/#{city}/rus/#{name}/menus/#{element[0]}", { :weekday => element[1], :menu => element[2], :timestamp => element[3] })

    raise "Firebase HTTP #{response.code}" unless response.success?

    # Return the response
    puts "[GETTING DATA > #{city} > #{name}] Response: #{response.code}. Finished for #{element[0]}."
  end
end

# Convert the data hash to an array
data_array = data.to_a

# Repeat for each city
data.each do |city|
  # Get the city name
  city_name = city[0]

  # Display the city name
  puts "[GETTING DATA > #{city_name}] Starting..."

  # Get the RU list
  rus = city[1]["rus"]

  # Check if the RU list is present
  if rus.nil?
    puts "[GETTING DATA > #{city_name}] No RUs found. Skipping..."
    next
  end

  # Repeat for each RU
  rus.each do |ru_name, ru_data|
    # Get the RU URL
    url = ru_data["url"]

    # Call the function to scrape the menu
    begin
      firebase = Firebase::Client.new(ENV.fetch('BASE_URL'), ENV.fetch('FIREBASE_KEY'))
      pauses = CollectionPauses.for_client(firebase, city_name, ru_name)
      if CollectionPauses.active?(pauses, CollectionPauses.today)
        puts "[UFABC] #{city_name}/#{ru_name}: coleta pausada"
        next
      end
      # Add delay to avoid being blocked
      sleep(10)
      scrape_menu(ru_name, url, city_name, firebase, pauses)
    rescue StandardError => e
      warn "UFABC collection failed: #{e.class}: #{e.message}"
      raise
    end  
  end
end